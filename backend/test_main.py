import unittest

from fastapi.testclient import TestClient

from main import Player, Room, all_non_gandu_players_approved, app, reset_round


class RoomRuleTests(unittest.TestCase):
    def setUp(self):
        self.room = Room(
            code="ABC123",
            players={
                "one": Player("one", "One", is_host=True),
                "two": Player("two", "Two"),
                "three": Player("three", "Three"),
            },
            phase="approval",
            round_number=2,
            gandu_id="one",
            dares={"two": "Sing", "three": "Dance"},
            selected_dare="Dance",
        )

    def test_requires_every_non_selected_player_to_approve(self):
        self.room.approved_by.add("two")
        self.assertFalse(all_non_gandu_players_approved(self.room))
        self.room.approved_by.add("three")
        self.assertTrue(all_non_gandu_players_approved(self.room))

    def test_reset_round_keeps_players_and_round_number(self):
        reset_round(self.room)
        self.assertEqual(self.room.phase, "lobby")
        self.assertIsNone(self.room.gandu_id)
        self.assertIsNone(self.room.selected_dare)
        self.assertEqual(self.room.dares, {})
        self.assertEqual(self.room.approved_by, set())
        self.assertEqual(set(self.room.players), {"one", "two", "three"})
        self.assertEqual(self.room.round_number, 2)


class RoomFlowTests(unittest.TestCase):
    def test_room_can_complete_a_round(self):
        client = TestClient(app)
        created = client.post("/api/rooms", json={"name": "Host"})
        self.assertEqual(created.status_code, 200)
        host = created.json()

        joined = client.post(
            f"/api/rooms/{host['room_code']}/join",
            json={"name": "Guest"},
        )
        self.assertEqual(joined.status_code, 200)
        guest = joined.json()

        with client.websocket_connect(
            f"/ws/{host['room_code']}/{host['player_id']}"
        ) as host_socket, client.websocket_connect(
            f"/ws/{guest['room_code']}/{guest['player_id']}"
        ) as guest_socket:
            host_socket.receive_json()
            host_socket.receive_json()
            guest_socket.receive_json()

            host_socket.send_json({"type": "start_round"})
            host_state = host_socket.receive_json()
            guest_socket.receive_json()
            gandu_id = host_state["gandu_id"]
            gandu_socket = host_socket if gandu_id == host["player_id"] else guest_socket
            other_socket = guest_socket if gandu_socket is host_socket else host_socket

            other_socket.send_json({"type": "submit_dare", "dare": "Tell a joke"})
            host_socket.receive_json()
            guest_socket.receive_json()
            host_socket.send_json({"type": "select_dare"})
            self.assertEqual(host_socket.receive_json()["phase"], "performing")
            guest_socket.receive_json()

            gandu_socket.send_json({"type": "mark_done"})
            self.assertEqual(host_socket.receive_json()["phase"], "approval")
            guest_socket.receive_json()
            other_socket.send_json({"type": "approve"})
            self.assertEqual(host_socket.receive_json()["phase"], "lobby")
            guest_socket.receive_json()


if __name__ == "__main__":
    unittest.main()
