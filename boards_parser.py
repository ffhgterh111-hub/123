# -*- coding: utf-8 -*-
"""
BoardsTxtParser – reads custom boards.txt and builds FQBN strings.
"""

from pathlib import Path

class BoardsTxtParser:
    def __init__(self, boards_txt_path):
        self.path = Path(boards_txt_path)
        self.raw = {}
        self.boards = {}
        self._parse()

    def _parse(self):
        if not self.path.exists():
            return
        with open(self.path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    continue
                key, _, value = line.partition("=")
                self.raw[key.strip()] = value.strip()

        board_ids = set()
        for key in self.raw:
            parts = key.split(".")
            if len(parts) >= 2 and parts[1] == "name":
                board_ids.add(parts[0])

        for bid in sorted(board_ids):
            self.boards[bid] = self._parse_board(bid)

    def _parse_board(self, board_id):
        board = {
            "id": board_id,
            "name": self.raw.get(f"{board_id}.name", board_id),
            "menus": {},
            "properties": {}
        }
        prefix = f"{board_id}."
        for key, value in self.raw.items():
            if not key.startswith(prefix):
                continue
            rel = key[len(prefix):]
            if rel.startswith("menu."):
                mp = rel[5:].split(".")
                if len(mp) >= 2:
                    menu_id = mp[0]
                    option_id = mp[1]
                    if menu_id not in board["menus"]:
                        menu_label = self.raw.get(f"menu.{menu_id}", menu_id)
                        board["menus"][menu_id] = {"label": menu_label, "options": {}}
                    if len(mp) == 2:
                        board["menus"][menu_id]["options"][option_id] = value
            else:
                board["properties"][rel] = value
        return board

    def get_board_list(self):
        result = []
        for bid, board in self.boards.items():
            result.append({
                "id": bid,
                "name": board["name"],
                "has_menus": bool(board["menus"]),
                "menus": board["menus"]
            })
        return result

    def get_board_menus(self, board_id):
        board = self.boards.get(board_id)
        return board["menus"] if board else {}

    def build_fqbn(self, board_id, menu_selections=None, vendor="custom", arch="avr"):
        fqbn = f"{vendor}:{arch}:{board_id}"
        if menu_selections:
            opts = [f"{mid}={oid}" for mid, oid in menu_selections.items()]
            if opts:
                fqbn += ":" + ",".join(opts)
        return fqbn