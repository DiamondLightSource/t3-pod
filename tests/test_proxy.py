"""Run with python3 -m unittest test_proxy from this directory."""

import socket
import unittest
from unittest.mock import Mock, patch

from t3_pod import proxy


class Policy(unittest.TestCase):
    def test_modes(self):
        for authority in (
            "github.com:22",
            "github.com:23",
            "127.0.0.1:443",
            "localhost:443",
            "[::1]:443",
            "[::ffff:192.168.1.1]:443",
            "user@github.com:443",
            "a.local:443",
            "a.lan:443",
            "2130706433:443",
        ):
            self.assertIsNone(proxy.destination(authority, None), authority)
        rules = {"github.com", "*.python.org"}
        self.assertEqual(proxy.destination("GitHub.com:443", rules), "github.com")
        self.assertEqual(proxy.destination("a.python.org:443", rules), "a.python.org")
        for host in ("evilpython.org", "python.org", "github.com.example.org"):
            self.assertIsNone(proxy.destination(host + ":443", rules))
            self.assertEqual(proxy.destination(host + ":443", None), host)

    @patch(
        "t3_pod.proxy.subprocess.check_output",
        return_value=b'[{"dst":"default"},{"dst":"8.8.8.0/24"},{"dst":"1.1.1.1","scope":"host"}]',
    )
    def test_routes(self, _: Mock):
        excluded = proxy.routes()
        for ip in (
            "127.0.0.1",
            "0.0.0.0",
            "169.254.4.4",
            "100.64.0.1",
            "192.168.1.1",
            "172.16.1.1",
            "10.0.0.1",
            "224.0.0.1",
            "8.8.8.8",
            "1.1.1.1",
        ):
            self.assertFalse(proxy.permitted(ip, excluded), ip)
        self.assertTrue(proxy.permitted("9.9.9.9", excluded))

    @patch("t3_pod.proxy.routes", return_value=[])
    @patch("t3_pod.proxy.socket.getaddrinfo")
    def test_dns_change_and_redirect(self, lookup: Mock, _: Mock):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("9.9.9.9", 443))
        private = (*public[:4], ("10.0.0.1", 443))
        lookup.side_effect = [[public], [private], [public, private], []]
        self.assertEqual(proxy.resolve("example.org"), public[4])
        lookup.assert_called_once_with(
            "example.org.", 443, socket.AF_INET, socket.SOCK_STREAM
        )
        self.assertIsNone(proxy.resolve("example.org"))
        self.assertIsNone(proxy.resolve("redirect.example.org"))
        self.assertIsNone(proxy.resolve("ipv6.example.org"))
