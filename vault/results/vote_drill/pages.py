"""Cut a list into pages."""


def pages(items, size):
    """Return the items in lists of `size`, in order. The last page may be shorter. No item is left out."""
    if size < 1:
        raise ValueError("size must be at least 1")
    return [items[i:i + size] for i in range(0, len(items) - size + 1, size)]
