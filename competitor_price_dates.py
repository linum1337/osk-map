"""Price-tier dates, kept separate from catalogue and HTTP timestamps."""
from datetime import date, datetime
import re

_DATE = r'(?:\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})'
_MARK = re.compile(
    r'(?:дата\s+(?:формирования|установления|обновления)\s+цен[ыа]'
    r'|цена\s+(?:сформирована|установлена|обновлена)\s*(?:на|от)?'
    r'|price\s+(?:set|updated)\s+(?:on|at))\s*[:—-]?\s*('
    + _DATE + r')(?![\d.])', re.I)
_FIELDS = ('priceCreatedAt', 'priceFormationDate', 'priceUpdatedAt', 'priceDate', 'price_created_at', 'price_formation_date', 'price_updated_at', 'price_date')
_ATTRS = ('data-price-created-at', 'data-price-formation-date', 'data-price-updated-at', 'data-price-date')
_IGNORE = re.compile(r'recommend|similar|related|viewed|old[_-]?price|price[_-]?old', re.I)
_SELECTOR = '.price-date, .price-updated-at, .price-formation-date, .price-created-at, [itemprop="priceDate"], [itemprop="priceCreatedAt"], [itemprop="priceFormationDate"], [itemprop="priceUpdatedAt"]'


def explicit_date(raw):
    """Only a full calendar date or an ISO timestamp in an explicit price field."""
    if not isinstance(raw, str):
        return ''
    raw = raw.strip()
    try:
        if re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', raw):
            return datetime.strptime(raw, '%d.%m.%Y').date().isoformat()
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
            return date.fromisoformat(raw).isoformat()
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?', raw):
            return datetime.fromisoformat(raw.replace('Z', '+00:00')).date().isoformat()
    except ValueError:
        pass
    return ''


def _assign(offer, matches):
    found = [(value, evidence) for raw, evidence in matches if (value := explicit_date(raw))]
    if found and len({value for value, _ in found}) == 1:
        offer.update(priceSourceDate=found[0][0], priceSourceDateEvidence=found[0][1])
    return offer


def from_mapping(offer, fields):
    """Call only for the same verified offer/variant, never product metadata."""
    return _assign(offer, [(fields.get(key), key) for key in _FIELDS])


def from_offer_node(offer, node):
    """Use a single price tier's markup, not an entire product or results page."""
    if node is None:
        return offer
    def belongs(child):
        current = child if getattr(child, 'name', None) else child.parent
        while current is not None and current is not node:
            if current.get('itemtype', '').endswith(('/Product', '/Offer')) or _IGNORE.search(' '.join(current.get('class', []))):
                return False
            current = current.parent
        return current is node

    attrs = [(node.get(key), key) for key in _ATTRS]
    # Nested product/offer content and recommendations cannot date the current tier.
    local_text = ' '.join(x.strip() for x in node.strings if x.strip() and belongs(x))
    labelled = [(m[1], m[0]) for m in _MARK.finditer(local_text)]
    for child in node.select(_SELECTOR):
        if belongs(child):
            label = child.get('itemprop') or ' '.join(child.get('class', []))
            value = child.get('content') or child.get('datetime') or child.get_text(' ', strip=True)
            attrs.append((value, label))
    return _assign(offer, attrs + labelled)


def valid_checked(raw):
    if not isinstance(raw, str):
        return False
    if explicit_date(raw) != raw[:10]:
        return False
    if len(raw) == 10:
        return bool(raw)
    try:
        return datetime.fromisoformat(raw.replace('Z', '+00:00')).tzinfo is not None
    except ValueError:
        return False


def stamped(tiers, checked):
    """Add an actual check time to newly observed tiers; preserve existing fields."""
    if not valid_checked(checked):
        return tiers
    return [dict(tier, priceCheckedAt=checked) if not tier.get('priceCheckedAt') and 'priceCheckedAt' not in tier else tier for tier in tiers]


def historic(tiers, checked, ambiguous_document=False, ambiguous_all=False):
    """Old rows had one checked time; mixed copied document tiers cannot inherit it."""
    if not valid_checked(checked):
        checked = None
    return [tier if 'priceCheckedAt' in tier else dict(tier, priceCheckedAt=None if ambiguous_all or ambiguous_document and tier.get('origin') == 'document' else checked) for tier in tiers]


def fingerprint_tiers(tiers):
    # Polling the same price does not add a history row. Its explicit vendor date can.
    return [{key: value for key, value in tier.items() if key != 'priceCheckedAt'} for tier in tiers]


def valid_import_price(tier):
    date_value = tier.get('priceSourceDate')
    evidence = tier.get('priceSourceDateEvidence')
    checked = tier.get('priceCheckedAt')
    return (
        ('priceCheckedAt' not in tier or checked is None or valid_checked(checked))
        and (('priceSourceDate' not in tier and 'priceSourceDateEvidence' not in tier)
             or (isinstance(date_value, str) and len(date_value) == 10 and explicit_date(date_value) == date_value
                 and isinstance(evidence, str) and 0 < len(evidence.strip()) <= 500))
    )
