"""Location name normalization, shared by the localities seed and the resolver.

`locality_aliases.alias_normalized` holds values produced by `normalize_alias`,
so a lookup must normalize its input with the same function. Changing the
function means rebuilding the seed (api/scripts/build_localities.py).
"""

import re
import unicodedata

# Dropped, not turned into spaces: Be'er Sheva = Beer Sheva, ת״א = תא.
_QUOTES = re.compile("['\"`´‘’‚“”„′″׳״]")
_NOT_ALNUM = re.compile(r"[\W_]+")
# Full and defective Hebrew spelling: קריית = קרית, תקווה = תקוה.
_DOUBLE_YOD_VAV = re.compile(r"([יו])\1+")


def normalize_alias(name: str) -> str:
    """Canonical form of a place name for alias lookup. May return ""."""
    text = unicodedata.normalize("NFKD", name)
    # Combining marks: Hebrew niqqud and Latin accents.
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = _QUOTES.sub("", text)
    text = _NOT_ALNUM.sub(" ", text).strip()
    return _DOUBLE_YOD_VAV.sub(r"\1", text)
