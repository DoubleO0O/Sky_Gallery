"""AT-SPI search rows from both generations of the Harbor result view."""
from types import SimpleNamespace
import unittest

from gallery import harbor_observer as observer


class Roles:
    LIST_ITEM, LIST, TABLE_CELL, TABLE, LABEL, PANEL, BUTTON = range(7)


class States:
    SELECTED, FOCUSED, SHOWING = range(3)


AT = SimpleNamespace(Role=Roles, StateType=States)
SALT = b"x"*32


class Node:
    def __init__(self, role, name="", *children):
        self.role = role
        self.name = name
        self.children = children
        self.parent = None
        for child in children:
            child.parent = self
        self.app = SimpleNamespace(bus_name=":1.27")
        self.states = {States.SELECTED, States.FOCUSED, States.SHOWING}

    def get_role(self):
        return self.role

    def get_parent(self):
        return self.parent

    def get_state_set(self):
        return SimpleNamespace(contains=self.states.__contains__)

    def get_name(self):
        return self.name

    def get_child_count(self):
        return len(self.children)

    def get_child_at_index(self, i):
        return self.children[i]


def row(kind=Roles.TABLE_CELL, parent=Roles.TABLE):
    column = Node(Roles.PANEL, "", Node(Roles.LABEL, "海 #07.jpg"), Node(Roles.LABEL, "/A B"))
    target = Node(kind, "", column, Node(Roles.LABEL, "● 标签"), Node(Roles.LABEL, "32 KB"))
    Node(parent, "", target)
    return target


class SelectionRows(unittest.TestCase):
    def test_list_and_single_column_grid_share_the_session_receipt(self):
        expected = observer.selection_code(SALT, "/A B", "海 #07.jpg")
        for item in (row(Roles.LIST_ITEM, Roles.LIST), row()):
            self.assertEqual(observer.row_code(item, AT, SALT), expected)
            self.assertNotEqual(observer.row_code(item, AT, b"y"*32), expected)

    def test_only_focused_visible_selected_file_rows_can_drive_the_viewer(self):
        for role, parent in ((Roles.TABLE_CELL, Roles.TABLE), (Roles.LIST_ITEM, Roles.LIST)):
            for absent in (States.FOCUSED, States.SHOWING, States.SELECTED):
                item = row(role, parent)
                item.states.remove(absent)
                self.assertIsNone(observer.row_code(item, AT, SALT))
        for item in (row(Roles.LABEL), row(Roles.BUTTON), row(parent=Roles.PANEL), row(parent=Roles.LIST)):
            self.assertIsNone(observer.row_code(item, AT, SALT))
        cell = row()
        cell.parent = None
        self.assertIsNone(observer.row_code(cell, AT, SALT))

    def test_foreign_or_incomplete_label_pairs_are_rejected(self):
        for locate in (lambda cell: cell.parent, lambda cell: cell.children[0],
                       lambda cell: cell.children[0].children[1]):
            item = row()
            locate(item).app.bus_name = ":1.28"
            self.assertIsNone(observer.row_code(item, AT, SALT))
        for value in ("", "● 标签", "../A", "/A/../B", "12 KB"):
            item = row()
            item.children[0].children[1].name = value
            self.assertIsNone(observer.row_code(item, AT, SALT))
        cell = row()
        cell.children = (Node(Roles.LABEL, "海 #07.jpg"),)
        self.assertIsNone(observer.row_code(cell, AT, SALT))

    def test_deep_or_cyclic_rows_do_not_trigger_unbounded_walks(self):
        for shape in ("cycle", "deep", "wide"):
            item = row()
            if shape == "cycle":
                item.children = (item,)
            elif shape == "deep":
                for _ in range(8):
                    item.children = (Node(Roles.PANEL, "", *item.children),)
            else:
                item.children = (Node(Roles.PANEL),)*12 + item.children
            self.assertIsNone(observer.row_code(item, AT, SALT))
