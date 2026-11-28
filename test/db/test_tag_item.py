from __future__ import annotations

from MyVideoExplorer.db.models.tag_item import TagItem


def test_tag_item_dataclass():
    item = TagItem(tag="Action", color="#ff0000", qty=5)
    assert item.tag == "Action"
    assert item.color == "#ff0000"
    assert item.qty == 5

    data = item.to_dict()
    assert data == {"tag": "Action", "color": "#ff0000", "qty": 5}

    restored = TagItem.from_dict(data)
    assert restored == item


def test_tag_item_from_dict_defaults():
    item = TagItem.from_dict({"tag": "  Comedy  "})
    assert item.tag == "Comedy"
    assert item.color == "#808080"
    assert item.qty == 0
