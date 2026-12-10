"""Keep Comfy's prompt worker alive, and unload before the next independent clip.

Comfy's own loop lives in the gitignored app folder. This node replaces that
loop at startup, before the worker thread begins.
"""
import sys


def install():
    modules = []
    for name in ("__main__", "main"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "prompt_worker_loop"):
            modules.append(mod)
    if not modules or any(getattr(mod, "_h3_worker_guard", False) for mod in modules):
        return
    guarded = _guarded_loop(modules[0])
    for mod in modules:
        mod.prompt_worker_loop = guarded
        mod._h3_worker_guard = True


def _guarded_loop(host):
    import asyncio
    import gc
    import logging
    import os
    import time

    execution = host.execution
    comfy = host.comfy
    args = host.args
    product_tips = host.product_tips
    hook_breaker_ac10a0 = host.hook_breaker_ac10a0

    async def prompt_worker_loop(q, server_instance, asset_manager, e):
        """Runs queued prompts. One failed clip leaves the worker open for the next."""
        current_time = 0.0
        last_gc_collect = 0
        need_gc = False
        gc_collect_interval = 10.0
        background_scan_paused = False
        running = set()
        changed = asyncio.Event()
        loop = asyncio.get_running_loop()
        q.on_change = lambda: loop.call_soon_threadsafe(changed.set)

        async def run_prompt(item, item_id):
            execution_start_time = time.perf_counter()
            prompt_id = item[1]
            run = None
            extra_data = {}
            remove_sensitive = lambda prompt: prompt[:5] + prompt[6:]
            try:
                server_instance.workflow_metadata[prompt_id] = item[3].get("workflow_metadata", {})
                sensitive = item[5]
                extra_data = item[3].copy()
                for key in sensitive:
                    extra_data[key] = sensitive[key]
                run = await e.execute_async(item[2], prompt_id, extra_data, item[4])
                q.task_done(item_id,
                            run.history_result,
                            status=execution.PromptQueue.ExecutionStatus(
                                status_str='success' if run.success else 'error',
                                completed=run.success,
                                messages=run.status_messages), process_item=remove_sensitive)
                if q.get_tasks_remaining() == 0:
                    asset_manager.resume_background_scan()
                if run.client_id is not None:
                    server_instance.send_sync("executing", {"node": None, "prompt_id": prompt_id}, run.client_id)
            except (KeyboardInterrupt, SystemExit):
                raise
            except BaseException:
                # A dead worker turns the next POST /prompt into "Server got itself in trouble".
                logging.exception("Prompt %s failed; the queue stays open", prompt_id)
                try:
                    if item_id in q.currently_running:
                        q.task_done(item_id, {},
                                    status=execution.PromptQueue.ExecutionStatus(
                                        status_str='error', completed=False, messages=[]),
                                    process_item=remove_sensitive)
                except Exception:
                    logging.exception("Could not record failed prompt %s", prompt_id)
            finally:
                server_instance.workflow_metadata.pop(prompt_id, None)

            if run is None:
                return
            execution_time = time.perf_counter() - execution_start_time
            if execution_time > 600:
                execution_time = time.strftime("%H:%M:%S", time.gmtime(execution_time))
                logging.info(f"Prompt executed in {execution_time}", extra={'color': 'green'})
            else:
                logging.info("Prompt executed in {:.2f} seconds".format(execution_time), extra={'color': 'green'})
            job_hint = product_tips.get_relevant_job_hint(args, os.environ, run.success, extra_data)
            if job_hint is not None:
                logging.info(job_hint)

        while True:
            try:
                for task in [item for item in running if item.done()]:
                    running.remove(task)
                    need_gc = True
                    try:
                        task.result()
                    except (KeyboardInterrupt, SystemExit):
                        raise
                    except BaseException:
                        logging.exception("Prompt worker continued after a failed prompt")

                # A free request that arrives with the next clip must run first.
                if not running:
                    flags = q.get_flags()
                    free_memory = flags.get("free_memory", False)
                    try:
                        if flags.get("unload_models", free_memory):
                            comfy.model_management.unload_all_models()
                            need_gc = True
                            last_gc_collect = 0
                        if free_memory:
                            e.reset()
                            need_gc = True
                            last_gc_collect = 0
                    except Exception:
                        logging.exception("Comfy could not free memory before the next prompt")

                queue_item = None
                if len(running) < args.max_concurrent_workflows:
                    await e.wait_for_start()
                    queue_item = q.get(timeout=0)
                if queue_item is not None:
                    item, item_id = queue_item
                    asset_manager.pause_background_scan()
                    background_scan_paused = True
                    task = asyncio.create_task(run_prompt(item, item_id))
                    task.add_done_callback(lambda done: changed.set())
                    running.add(task)
                    await asyncio.sleep(0)
                    continue

                if running:
                    await changed.wait()
                    changed.clear()
                    continue

                if need_gc:
                    current_time = time.perf_counter()
                    if (current_time - last_gc_collect) > gc_collect_interval:
                        gc.collect()
                        comfy.model_management.soft_empty_cache()
                        last_gc_collect = current_time
                        need_gc = False
                        hook_breaker_ac10a0.restore_functions()
                        asset_manager.queue_output_scan()
                        asset_manager.resume_background_scan()
                        background_scan_paused = False

                timeout = 1000.0
                if need_gc:
                    timeout = max(gc_collect_interval - (current_time - last_gc_collect), 0.0)
                try:
                    await asyncio.wait_for(changed.wait(), timeout)
                except asyncio.TimeoutError:
                    pass
                changed.clear()
            except BaseException:
                if background_scan_paused:
                    try:
                        asset_manager.resume_background_scan()
                    except Exception:
                        logging.exception("Failed to resume background asset scanning after prompt worker failure")
                raise

    return prompt_worker_loop
