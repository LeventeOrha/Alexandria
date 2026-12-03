"""
Code that handles category names
Reading categories in from the categories.yml file
"""

import alexandria.utils as u
from alexandria.decorators import error_handler
import yaml
import re
import unicodedata

@error_handler
def readCategories() -> dict[str, dict]:
    """
    Read categories and their translations
    """
    params = u.readSettings()

    with open(params["categories"], "rt", encoding="utf-8") as inp:
        categories = yaml.safe_load(inp)

    return categories

@error_handler
def listCategories(lang: str = "en") -> list[str]:
    """
    List out all available categories
    """
    categories = readCategories()["categories"]
    cats = []
    for cat in categories.values():
        cats.append(cat[lang])
    return cats

@error_handler
def translateCategories(cats: list, lang: str = "en") -> list[str]:
    """
    Translate a list of categories into what is in the database

    Returns
    -------
    res: `list[str]`
        Translated AND filtered categories
    """
    categories = readCategories()["categories"]

    if lang not in next(iter(categories.values())):
        raise NotImplementedError(f"Language '{lang}' is not available yet. Sorry!")

    res = []

    cats[:] = [s.lower() for s in cats]

    for key in categories:
        if categories[key][lang].lower() in cats:
            if key not in res: # Avoid double categories
                res.append(key)
    
    return res

@error_handler
def normalizeText(s: str):
    """
    From a complicated text, make it just English alphabet characters
    Replace every sign with "+"
    """
    # Decompose unicode characters
    s = unicodedata.normalize("NFKD", s)

    # Remove diacritics (accents)
    s = "".join(c for c in s if not unicodedata.combining(c))

    # Replace non-alphanumeric runs with "+"
    s = re.sub(r"[^A-Za-z0-9]+", "-", s)

    # Trim leading/trailing "+"
    s = s.strip("+")
    
    return s

@error_handler
def translateProperty(key: str, lang: str):
    """
    Translate a property from any language to the in-code language
    """
    properties = readCategories()["properties"]

    if lang not in next(iter(properties.values())):
        raise NotImplementedError(f"Language '{lang}' is not available yet. Sorry!")
    
    for prop in properties:
        for i in range(len(properties[prop][lang])):
            properties[prop][lang][i] = properties[prop][lang][i].lower()
        if key in properties[prop][lang]:
            return prop