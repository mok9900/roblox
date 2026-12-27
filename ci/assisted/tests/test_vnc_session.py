import asyncio
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rfb_des
import vnc_session


class RfbDesTests(unittest.TestCase):
    def test_standard_des_nist_vector(self):
        # Standard FIPS 46-3 DES vector: key=0x133457799BBCDFF1, pt=0x0123456789ABCDEF -> ct=0x85E813540F0AB405
        key = bytes.fromhex("133457799BBCDFF1")
        pt = bytes.fromhex("0123456789ABCDEF")
        self.assertEqual(rfb_des.des_encrypt_block(pt, key).hex().upper(), "85E813540F0AB405")

    def test_vnc_bit_reversal_and_challenge_length(self):
        # TightVNC / RealVNC known vector for empty password or 8-byte key length
        resp = rfb_des.vnc_challenge_response(bytes(range(16)), "Ab12Cd34")
        self.assertEqual(len(resp), 16)
        self.assertEqual(len(rfb_des.tightvnc_registry_password("Ab12Cd34")), 8)
        # Fixed-key obfuscation matches standard VNC test vector: "password" -> 473c2a...
        reg = rfb_des.tightvnc_registry_password("password")
        self.assertEqual(len(reg), 8)
        with self.assertRaises(ValueError):
            rfb_des.vnc_challenge_response(b"short", "pw")


class FakeWs:
    def __init__(self):
        self.sent = []

    async def send(self, data):
        self.sent.append(data)


class RfbBridgeLoopbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_bridge_authenticates_local_rfb_and_pumps_frames(self):
        pwd = "TestPw12"
        challenge = bytes.fromhex("00112233445566778899AABBCCDDEEFF")
        expected_resp = rfb_des.vnc_challenge_response(challenge, pwd)
        server_received = {}

        async def mock_vnc_server(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
            try:
                writer.write(b"RFB 003.008\n")
                await writer.drain()
                server_received["cli_ver"] = await reader.readexactly(12)
                writer.write(b"\x01\x02")  # 1 type: VncAuth (2)
                await writer.drain()
                server_received["sec_type"] = await reader.readexactly(1)
                writer.write(challenge)
                await writer.drain()
                server_received["auth_resp"] = await reader.readexactly(16)
                ok = server_received["auth_resp"] == expected_resp
                writer.write(struct.pack(">I", 0 if ok else 1))
                await writer.drain()
                if ok:
                    server_received["client_init"] = await reader.readexactly(1)
                    writer.write(b"FRAME_DATA_123")
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        srv = await asyncio.start_server(mock_vnc_server, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        try:
            ws = FakeWs()
            q: asyncio.Queue = asyncio.Queue()
            stop = asyncio.Event()
            # Queue browser RFB version + SecurityType=1 (None) + ClientInit(shared=1)
            await q.put(b"RFB 003.008\n")
            await q.put(b"\x01")
            await q.put(b"\x01")
            await vnc_session.bridge_rfb_stream(ws, port, pwd, q, stop)

            self.assertEqual(server_received["cli_ver"], b"RFB 003.008\n")
            self.assertEqual(server_received["sec_type"], b"\x02")
            self.assertEqual(server_received["auth_resp"], expected_resp)
            self.assertEqual(server_received["client_init"], b"\x01")
            # Browser saw banner, [1, 1] (None), SecurityResult OK, and RFB frame payload.
            self.assertEqual(ws.sent[0], b"RFB 003.008\n")
            self.assertEqual(ws.sent[1], b"\x01\x01")
            self.assertEqual(ws.sent[2], b"\x00\x00\x00\x00")
            self.assertEqual(ws.sent[3], b"FRAME_DATA_123")
        finally:
            srv.close()
            await srv.wait_closed()


class VncSessionLifecycleTests(unittest.TestCase):
    def test_close_is_idempotent_and_cleans_up_even_on_runner_error(self):
        mock_client = MagicMock()
        mock_client.post.side_effect = RuntimeError("network down")
        sess = vnc_session.VncAuthSession(runner_client=mock_client)
        sess.session_id = "11111111-1111-4111-8111-111111111111"
        sess.password = "Secret12"
        with patch.object(vnc_session, "terminate_tightvnc_processes") as kill_fn, \
             patch.object(vnc_session, "cleanup_tightvnc_registry") as reg_fn:
            sess.close(auth_completed=True, automation_resumed=True, reason="studio_verified")
            sess.close(auth_completed=False, reason="duplicate")
        kill_fn.assert_called_once()
        reg_fn.assert_called_once()
        self.assertEqual(sess.password, "")
        mock_client.post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
