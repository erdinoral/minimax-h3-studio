import json
from pathlib import Path

keys = {
    "settings.theme.h3V2": {"tr": "H3 Studio V2", "en": "H3 Studio V2", "fr": "H3 Studio V2", "es": "H3 Studio V2", "de": "H3 Studio V2", "pl": "H3 Studio V2"},
    "settings.theme.indigo": {"tr": "İndigo", "en": "Indigo", "fr": "Indigo", "es": "Índigo", "de": "Indigo", "pl": "Indygo"},
    "settings.theme.preview": {"tr": "Seçili stil önizlemesi", "en": "Preview of the selected style", "fr": "Aperçu du style sélectionné", "es": "Vista previa del estilo seleccionado", "de": "Vorschau des gewählten Stils", "pl": "Podgląd wybranego stylu"},
    "settings.theme.v2Preview": {"tr": "H3 Studio V2 önizlemesi", "en": "H3 Studio V2 preview", "fr": "Aperçu H3 Studio V2", "es": "Vista previa de H3 Studio V2", "de": "Vorschau von H3 Studio V2", "pl": "Podgląd H3 Studio V2"},
    "settings.theme.returnClassic": {"tr": "Önceki stile dön", "en": "Return to the previous style", "fr": "Revenir au style précédent", "es": "Volver al estilo anterior", "de": "Zum vorherigen Stil zurück", "pl": "Wróć do poprzedniego stylu"},
    "director.volume": {"tr": "Ses", "en": "Volume", "fr": "Volume", "es": "Volumen", "de": "Lautstärke", "pl": "Głośność"},
    "director.fullscreen": {"tr": "Tam ekran", "en": "Fullscreen", "fr": "Plein écran", "es": "Pantalla completa", "de": "Vollbild", "pl": "Pełny ekran"},
    "ui.navMore": {"tr": "Diğer", "en": "More", "fr": "Plus", "es": "Más", "de": "Mehr", "pl": "Więcej"},
    "director.v2.filmWide": {"tr": "Üst ayarlar filmin tamamına uygulanır.", "en": "Top settings apply to the whole film.", "fr": "Les réglages du haut s’appliquent à tout le film.", "es": "Los ajustes superiores se aplican a toda la película.", "de": "Die oberen Einstellungen gelten für den ganzen Film.", "pl": "Górne ustawienia dotyczą całego filmu."},
    "director.v2.shotScope": {"tr": "Sağdaki ayarlar seçili çekime aittir.", "en": "The settings on the right belong to the selected shot.", "fr": "Les réglages de droite concernent le plan sélectionné.", "es": "Los ajustes de la derecha pertenecen al plano seleccionado.", "de": "Die Einstellungen rechts gehören zur gewählten Einstellung.", "pl": "Ustawienia po prawej dotyczą wybranego ujęcia."},
    "director.v2.tabSummary": {"tr": "Özet", "en": "Summary", "fr": "Résumé", "es": "Resumen", "de": "Überblick", "pl": "Podsumowanie"},
    "director.v2.tabCamera": {"tr": "Kamera ve ışık", "en": "Camera and light", "fr": "Caméra et lumière", "es": "Cámara y luz", "de": "Kamera und Licht", "pl": "Kamera i światło"},
    "director.v2.tabPrompt": {"tr": "Prompt", "en": "Prompt", "fr": "Prompt", "es": "Prompt", "de": "Prompt", "pl": "Prompt"},
    "director.v2.tabPhysics": {"tr": "Fizik", "en": "Physics", "fr": "Physique", "es": "Física", "de": "Physik", "pl": "Fizyka"},
    "director.v2.tabSound": {"tr": "Ses", "en": "Sound", "fr": "Son", "es": "Sonido", "de": "Ton", "pl": "Dźwięk"},
    "director.v2.visualMenu": {"tr": "Görsel dil", "en": "Visual language", "fr": "Langage visuel", "es": "Lenguaje visual", "de": "Bildsprache", "pl": "Język wizualny"},
    "director.v2.qualityMenu": {"tr": "Kalite", "en": "Quality", "fr": "Qualité", "es": "Calidad", "de": "Qualität", "pl": "Jakość"},
    "director.v2.advancedMenu": {"tr": "Gelişmiş üretim", "en": "Advanced production", "fr": "Production avancée", "es": "Producción avanzada", "de": "Erweiterte Produktion", "pl": "Produkcja zaawansowana"},
    "director.v2.scenePicker": {"tr": "Sahne", "en": "Scene", "fr": "Scène", "es": "Escena", "de": "Szene", "pl": "Scena"},
    "director.v2.zoom": {"tr": "Yakınlaştır", "en": "Zoom", "fr": "Zoom", "es": "Zoom", "de": "Zoom", "pl": "Powiększenie"},
    "director.v2.zoomOut": {"tr": "Uzaklaştır", "en": "Zoom out", "fr": "Dézoomer", "es": "Alejar", "de": "Verkleinern", "pl": "Pomniejsz"},
    "director.v2.zoomIn": {"tr": "Yakınlaştır", "en": "Zoom in", "fr": "Zoomer", "es": "Acercar", "de": "Vergrößern", "pl": "Powiększ"},
}

root = Path(__file__).resolve().parents[1] / "static"
text = (root / "i18n.js").read_text(encoding="utf-8")
for lang in ("tr", "en"):
    anchor = '      "dir.queueTitle":'
    block = "".join(f'      "{key}": {json.dumps(value[lang], ensure_ascii=False)},\n' for key, value in keys.items())
    if f'"{next(iter(keys))}"' in text and lang == "tr":
        break
    text = text.replace(anchor, block + anchor, 1)
(root / "i18n.js").write_text(text, encoding="utf-8")
for lang in ("fr", "es", "de", "pl"):
    path = root / "i18n" / f"{lang}.json"
    pack = json.loads(path.read_text(encoding="utf-8"))
    for key, value in keys.items():
        pack[key] = value[lang]
    path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(len(keys))
