from __future__ import annotations

from MyVideoExplorer.folder_list.folder_navigation_controller import (
    FolderNavigationController,
)


def test_add_empty_folder_should_not_advance_history():
    controller = FolderNavigationController()
    controller.add_to_history("")

    assert controller._folder_history == []
    assert not controller.can_go_backward()
    assert not controller.can_go_forward()


def test_add_folder_after_back_navigation_should_replace_forward_history():
    controller = FolderNavigationController()
    for path in ("/media/one", "/media/two", "/media/three"):
        controller.add_to_history(path)

    assert controller.get_backward_folder() == "/media/two"
    controller.add_to_history("/media/other")

    assert controller._folder_history == ["/media/one", "/media/two", "/media/other"]
    assert not controller.can_go_forward()
