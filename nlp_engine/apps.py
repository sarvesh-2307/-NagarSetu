from django.apps import AppConfig


class NlpEngineConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'nlp_engine'

    def ready(self):
        # Warm up the singleton NLP classifier and Hinglish lexicon once at startup
        from .classifier import get_classifier
        from .normalizer import load_lexicon
        load_lexicon()
        get_classifier()
