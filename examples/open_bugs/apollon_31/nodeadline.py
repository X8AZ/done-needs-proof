from hypothesis import settings
settings.register_profile("nodeadline", deadline=None)
settings.load_profile("nodeadline")
