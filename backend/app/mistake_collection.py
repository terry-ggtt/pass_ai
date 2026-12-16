"""Collection membership shared by the API and personal study statistics."""


def included(row):
    """Return row's latest chronological manual/automatic membership; cancelling preserves old attempts while excluding current collection statistics."""
    for event in reversed(row.history):
        if event.get('kind')=='collection':return event['enabled']
        if event.get('exam_id'):return True
    return False
