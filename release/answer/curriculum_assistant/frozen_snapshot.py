"""Private JSON-compatible immutable values; attributes are never wire data.

Only trusted factory construction uses builtin mutators. Explicit forced
dict/list builtin mutation by privileged Python code is outside this contract.
"""
from copy import deepcopy
import hashlib
from threading import RLock
from types import MappingProxyType

# Constant-size synchronization only: no global snapshot/cache/owner entries.
_TEMPLATE_LOCK = RLock()


def _deny(*args, **kwargs):
    raise TypeError('IMMUTABLE_GRAPH_SNAPSHOT')


class _FrozenDict(dict):
    __slots__ = ('_snapshot_digest', '_snapshot_templates')
    __init__ = __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _deny
    __setattr__ = __delattr__ = _deny

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        result = {}
        memo[id(self)] = result
        for key, value in self.items():
            result[deepcopy(key, memo)] = deepcopy(value, memo)
        return result


class _FrozenList(list):
    __slots__ = ('_snapshot_digest',)
    __init__ = __setitem__ = __delitem__ = append = clear = extend = insert = pop = remove = reverse = sort = __iadd__ = __imul__ = _deny
    __setattr__ = __delattr__ = _deny

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        result = []
        memo[id(self)] = result
        result.extend(deepcopy(value, memo) for value in self)
        return result


def freeze(value, memo=None):
    """Detach every JSON container; preserve JSON values and alias structure."""
    if type(value) in (_FrozenDict, _FrozenList):
        return value
    if memo is None:
        memo = {}
    if id(value) in memo:
        return memo[id(value)]
    if isinstance(value, dict):
        result = dict.__new__(_FrozenDict)
        memo[id(value)] = result
        dict.__init__(result, ((key, freeze(child, memo)) for key, child in value.items()))
        object.__setattr__(result, '_snapshot_digest', None)
        object.__setattr__(result, '_snapshot_templates', None)
        return result
    if isinstance(value, list):
        result = list.__new__(_FrozenList)
        memo[id(value)] = result
        list.__init__(result, (freeze(child, memo) for child in value))
        object.__setattr__(result, '_snapshot_digest', None)
        return result
    if isinstance(value, tuple):
        result = tuple(freeze(child, memo) for child in value)
        memo[id(value)] = result
        return result
    if value is None or type(value) in (str, int, float, bool):
        return value
    raise TypeError('GRAPH_SNAPSHOT_NON_JSON_VALUE:' + type(value).__name__)


def cached_digest(value, canonical):
    """Only exact private types qualify. Standard JSON/hash runs on first use."""
    if type(value) not in (_FrozenDict, _FrozenList):
        return None
    result = value._snapshot_digest
    if result is None:
        result = hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()
        object.__setattr__(value, '_snapshot_digest', result)
    return result


def cached_template(value, key, build):
    """Owner-local pure JSON expectations only, never IO/query/proof results.

    Exact private frozen dictionaries are already detached by seal_snapshot.
    Mutable/subclass inputs return None and retain their original validation.
    Publish immutable values only after successful construction. The map itself
    is read-only; builders and owners are never retained globally or in entries.
    """
    if type(value) is not _FrozenDict:
        return None
    with _TEMPLATE_LOCK:
        templates=value._snapshot_templates
        if templates is not None and key in templates:
            return templates[key]
        result=freeze(build())
        object.__setattr__(value, '_snapshot_templates',
            MappingProxyType({**(templates or {}), key:result}))
        return result
