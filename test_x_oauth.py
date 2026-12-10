import importlib.util
import os
import unittest
from unittest.mock import Mock, patch

import x_oauth


@unittest.skipUnless(
    importlib.util.find_spec("requests") and importlib.util.find_spec("nacl"),
    "X OAuth tests require requests and PyNaCl",
)
class OAuthTests(unittest.TestCase):
    def setUp(self):
        import requests
        from nacl import encoding, public

        self.requests = requests
        self.private_key = public.PrivateKey.generate()
        self.box = public.SealedBox(self.private_key)
        self.encoder = encoding.Base64Encoder
        self.key = self.response({
            "key": self.private_key.public_key.encode(self.encoder).decode("ascii"),
            "key_id": "test-key-id",
        })
        self.tokens = self.response({
            "access_token": "test-access",
            "refresh_token": "test-refresh-next",
        })
        self.account = self.response({"data": {"username": "roboone_garage"}})
        self.events = []
        self.enterContext(patch.dict(os.environ, {
            "GITHUB_REPOSITORY": "example/watch",
            "X_CLIENT_ID": "test-client",
            "X_CLIENT_SECRET": "test-client-secret",
            "X_REFRESH_TOKEN": "test-refresh",
            "X_SECRET_STORE_TOKEN": "test-github-token",
        }))
        self.http = self.enterContext(patch.object(requests, "request", side_effect=self.request))
        self.save = self.enterContext(patch.object(requests, "put", side_effect=self.save_secret))

    @staticmethod
    def response(payload, status=200):
        response = Mock(status_code=status)
        response.json.return_value = payload
        return response

    def request(self, method, url, **kwargs):
        self.events.append(url)
        self.assertFalse(kwargs["allow_redirects"])
        if url.endswith("/public-key"):
            return self.key
        if url == x_oauth.TOKEN_URL:
            self.assertEqual(method, "POST")
            self.assertEqual(kwargs["auth"], ("test-client", "test-client-secret"))
            self.assertEqual(kwargs["data"], {
                "grant_type": "refresh_token", "refresh_token": "test-refresh",
            })
            return self.tokens
        self.assertEqual(kwargs["headers"], {"Authorization": "Bearer test-access"})
        if url == x_oauth.ACCOUNT_URL:
            return self.account
        self.assertEqual(url, x_oauth.POST_URL)
        self.assertEqual(kwargs["json"], {"text": "test post"})
        return self.response({"data": {"id": "1234"}}, status=201)

    def save_secret(self, url, *, json, **kwargs):
        self.events.append("save")
        self.assertTrue(url.endswith("/environments/x-posting/secrets/X_REFRESH_TOKEN"))
        self.assertEqual(json["key_id"], "test-key-id")
        self.assertEqual(self.box.decrypt(json["encrypted_value"], self.encoder), b"test-refresh-next")
        return self.response({}, status=204)

    def test_rotation_is_saved_before_the_access_token_is_used(self):
        sender = x_oauth.make_sender(20)
        self.assertEqual(sender("test post", 20), "1234")
        self.assertEqual(self.events, [
            "https://api.github.com/repos/example/watch/environments/x-posting/secrets/public-key",
            x_oauth.TOKEN_URL, "save", x_oauth.ACCOUNT_URL, x_oauth.POST_URL,
        ])

    def test_cannot_use_token_when_replacement_persistence_fails(self):
        self.save.side_effect = self.requests.ConnectionError
        with self.assertRaisesRegex(RuntimeError, "Could not save"):
            x_oauth.make_sender(20)
        self.assertEqual(self.events.count(x_oauth.TOKEN_URL), 1)
        self.assertNotIn(x_oauth.ACCOUNT_URL, self.events)
        self.assertNotIn(x_oauth.POST_URL, self.events)
        self.assertEqual(self.save.call_count, 3)

    def test_wrong_account_cannot_publish(self):
        self.account = self.response({"data": {"username": "another_account"}})
        with self.assertRaisesRegex(RuntimeError, "does not belong"):
            x_oauth.make_sender(20)
        self.assertNotIn(x_oauth.POST_URL, self.events)

    def test_unavailable_github_key_does_not_consume_refresh_token(self):
        self.key = self.response({}, status=403)
        with self.assertRaisesRegex(RuntimeError, "GitHub environment key returned HTTP 403"):
            x_oauth.make_sender(20)
        self.assertNotIn(x_oauth.TOKEN_URL, self.events)
        self.save.assert_not_called()
