from __future__ import annotations

from MyVideoExplorer.db.models.tag_item import TagItem


def test_tag_item_round_trip_and_from_dict_defaults():
    item = TagItem(tag="Action", color="#ff0000", qty=5)

    data = item.to_dict()
    assert data == {"tag": "Action", "color": "#ff0000", "qty": 5}
    assert TagItem.from_dict(data) == item

    defaulted = TagItem.from_dict({"tag": "  Comedy  "})
    assert defaulted.tag == "Comedy"
    assert defaulted.color == "#808080"
    assert defaulted.qty == 0
