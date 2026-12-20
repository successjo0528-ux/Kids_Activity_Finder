from .base import BaseScraper
from .seongnam_lib import SeongnamLibraryScraper
from .seongnam_city import SeongnamCityScraper
from .gwacheon_sci import GwacheonScienceScraper
from .museum import MuseumScraper
from .conventions import ConventionsScraper
from .contests import ContestsScraper
from .sports_events import SportsEventsScraper
from .kids_platforms import KidsPlatformsScraper
from .regional_museums_sports import RegionalMuseumsSportsScraper
from .concerts import ConcertsScraper
from .seoul_yeyak import SeoulYeyakScraper

ALL_SCRAPERS = [
    SeongnamLibraryScraper,
    SeongnamCityScraper,
    GwacheonScienceScraper,
    MuseumScraper,
    ConventionsScraper,
    ContestsScraper,
    SportsEventsScraper,
    KidsPlatformsScraper,
    RegionalMuseumsSportsScraper,
    ConcertsScraper,
    SeoulYeyakScraper,
]

__all__ = [
    "BaseScraper",
    "ALL_SCRAPERS",
    "SeongnamLibraryScraper",
    "SeongnamCityScraper",
    "GwacheonScienceScraper",
    "MuseumScraper",
    "ConventionsScraper",
    "ContestsScraper",
    "SportsEventsScraper",
    "KidsPlatformsScraper",
    "RegionalMuseumsSportsScraper",
    "ConcertsScraper",
    "SeoulYeyakScraper",
]
