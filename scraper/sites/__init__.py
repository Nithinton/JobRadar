from core.runner import BaseSiteScraper
from sites.deloitte import DeloitteCareersScraper
from sites.ibm import IBMCareersScraper
from sites.tcs import TCSCareersScraper

SITE_REGISTRY: dict[str, type[BaseSiteScraper]] = {
    "ibm": IBMCareersScraper,
    "deloitte": DeloitteCareersScraper,
    "tcs": TCSCareersScraper,
}
