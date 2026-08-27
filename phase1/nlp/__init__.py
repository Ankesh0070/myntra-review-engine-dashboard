from .fit_extractor import extract_fit_sentences, has_fit_mention
from .aspect_classifier import classify, polarity, fit_direction
from .bodytype_parser import parse as parse_bodytype, has_any_signal
from .verdict_aggregator import aggregate, MIN_FIT_REVIEWS
from .size_parser import extract_size_directions
