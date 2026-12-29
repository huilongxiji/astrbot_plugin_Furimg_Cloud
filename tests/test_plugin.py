"""离线回归测试。运行 python -m unittest discover -s tests。"""

import asyncio
import importlib
import json
import sys
import tempfile
import time
import unittest
from functools import partial
from pathlib import Path
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import httpx


class Image:
    def __init__(self, path):
        self.path = path

    async def convert_to_file_path(self):
        return str(self.path)

    @classmethod
    def fromFileSystem(cls, path):
        return cls(path)


class Plain:
    def __init__(self, text):
        self.text = text


def load_plugin():
    # 保留插件的相对导入，替代 AstrBot 的注册、消息和会话入口。
    package = ModuleType("furimg_test")
    package.__path__ = [str(Path(__file__).resolve().parents[1])]
    bot = MagicMock()
    api = bot.api
    api.message_components.Image = Image
    api.message_components.Plain = Plain
    api.star.Star = object
    api.star.register.side_effect = lambda *args: lambda cls: cls
    api.event.filter.command.side_effect = lambda name: lambda fn: fn
    api.event.filter.permission_type.side_effect = lambda role: lambda fn: fn
    waiter = bot.core.utils.session_waiter
    waiter.SessionFilter = object
    modules = {
        "furimg_test": package,
        "astrbot": bot,
        "astrbot.api": api,
        "astrbot.api.event": api.event,
        "astrbot.api.star": api.star,
        "astrbot.api.message_components": api.message_components,
        "astrbot.core": bot.core,
        "astrbot.core.utils.session_waiter": waiter,
    }
    with patch.dict(sys.modules, modules):
        return importlib.import_module("furimg_test.main"), package.fox


main, fox = load_plugin()


class Event:
    unified_msg_origin = "test:GroupMessage:42"

    def __init__(self, sender="a", text="", images=()):
        self.sender = sender
        self.message_str = text
        self.images = images
        self.send = AsyncMock()

    def get_sender_id(self):
        return self.sender

    def get_messages(self):
        return self.images

    def stop_event(self):
        pass

    def plain_result(self, text):
        return text

    def chain_result(self, chain):
        return chain


async def run_dialog(command, *replies):
    def decorator(callback):
        async def run(start, session_filter):
            controller = MagicMock()
            for reply in replies:
                if session_filter.filter(reply) == session_filter.filter(start):
                    await callback(controller, reply)
                    if controller.stop.called:
                        break
        return run

    with patch.object(main, "session_waiter", return_value=decorator):
        return [result async for result in command(Event())]


class PluginTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = fox.Huangqiu()
        self.client.account = "test"
        self.client.passwd = "test"
        self.client.cookie = "test-session"
        self.client.expires = time.time() + 300
        for target, key, value in (
            (main.plugin_config, "DATA_DIR", self.root),
            (main, "huangqiu", self.client),
        ):
            patcher = patch.object(target, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.plugin = object.__new__(main.FoxPlugin)
        self.plugin.config = {"group_shenhe": [Event.unified_msg_origin]}
        self.plugin._audit_lock = asyncio.Lock()

    async def test_old_host_never_receives_credentials(self):
        self.client.base_url = "https://CLOUD.FOXTAIL.CN:443"
        with patch.object(httpx, "AsyncClient") as client:
            ok, message = await self.client.send_email_code()
            self.assertFalse(ok)
            self.assertIn(fox.DEFAULT_BASE_URL, message)
            client.assert_not_called()

    async def test_random_and_certificate_error(self):
        def respond(request):
            self.assertEqual(str(request.url), fox.DEFAULT_BASE_URL + fox.FURIMG_RANDOM)
            self.assertEqual(request.headers["cookie"], "fur_session=test-session")
            raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]")

        factory = partial(httpx.AsyncClient, transport=httpx.MockTransport(respond))
        with patch.object(httpx, "AsyncClient", factory):
            ok, msg, _ = await self.client.random()
            self.assertFalse(ok)
            self.assertIn("证书校验失败", msg)

    async def test_first_login_and_random(self):
        def respond(request):
            if request.url.path == fox.USER_LOGIN:
                self.assertEqual(json.loads(request.content)["email_code"], "012345")
                self.assertNotIn("cookie", request.headers)
                return httpx.Response(
                    200, headers={"set-cookie": "fur_session=fresh; Max-Age=300"},
                    json={"ok": True, "login_token": "test-token"},
                )
            self.assertEqual(request.url.path, fox.FURIMG_RANDOM)
            self.assertEqual(request.headers["cookie"], "fur_session=fresh")
            return httpx.Response(200, json={"ok": True, "item": {"id": 17}})

        factory = partial(httpx.AsyncClient, transport=httpx.MockTransport(respond))
        with patch.object(httpx, "AsyncClient", factory):
            self.client.cookie = ""
            self.assertTrue((await self.client.login(email_code="012345"))[0])
            restored = fox.Huangqiu()
            restored.load_state()
            self.assertEqual(restored.login_token, "test-token")
            self.assertEqual(await restored.random(), (True, "", {"id": 17}))

    async def test_login_accepts_only_six_digits_from_initiator(self):
        self.client.send_email_code = AsyncMock(return_value=(True, "已发送"))
        self.client.login = AsyncMock(return_value=(True, "成功"))
        await run_dialog(
            self.plugin.fox_login,
            Event("b", "123456"), Event(text="123"), Event(text="012345"),
        )
        self.client.login.assert_awaited_once_with(email_code="012345")

    async def test_upload_review_and_retry(self):
        src = self.root / "source.png"
        src.write_bytes(b"test")
        image = Image(src)
        confirm = Event(text="确认")
        await run_dialog(
            self.plugin.fox_upload_image,
            Event("b", "退出"), Event(text="1"), Event(text="小白"), Event(text="无"),
            Event(images=[image, image]), Event(images=[image, Plain("文字")]),
            Event(images=[image]), confirm,
        )
        self.assertIn("等待本地", confirm.send.await_args.args[0])
        record = self.root / "resources/upload/user_data/1.json"
        payload = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual(payload["code"], 0)
        self.assertEqual((self.root / payload["path"]).read_bytes(), src.read_bytes())
        self.client._api = AsyncMock(side_effect=[
            (False, {}, "网络异常"), (True, {"id": 7}, ""),
        ])
        await run_dialog(self.plugin.fox_shenhe, Event("b", "拒绝"), Event(text="同意"))
        self.assertEqual(json.loads(record.read_text(encoding="utf-8"))["code"], 0)
        await run_dialog(self.plugin.fox_shenhe, Event(text="同意"))
        self.assertEqual(json.loads(record.read_text(encoding="utf-8"))["code"], 1)
        self.client._api.assert_awaited_with(
            "POST", fox.FURIMG_SUBMIT,
            body={"furry_name": "小白", "img_type": "毛毛照片",
                  "image_base64": "dGVzdA==", "message": ""},
        )

    async def test_invalid_images_stay_out_of_queue(self):
        path = self.root / "bad.jpg"
        for size in (0, fox.MAX_IMAGE_BYTES + 1):
            with path.open("wb") as f:
                f.truncate(size)
            self.assertFalse(await main.I_U_D_P.save({"path": str(path)}))
        self.assertFalse((self.root / "resources/upload").exists())

    async def test_second_review_is_blocked(self):
        async with self.plugin._audit_lock:
            result = await run_dialog(self.plugin.fox_shenhe)
            self.assertIn("正在审核", result[0])

    async def test_failed_receipt_does_not_repeat_submission(self):
        src = self.root / "source.png"
        src.write_bytes(b"test")
        await main.I_U_D_P.save({"path": str(src), "type": "0", "name": "test"})
        self.client.submit = AsyncMock(return_value=(True, "已提交"))
        approval = Event(text="同意")
        approval.send.side_effect = OSError("回执发送失败")
        await run_dialog(self.plugin.fox_shenhe, approval)
        self.assertEqual(await run_dialog(self.plugin.fox_shenhe), ["暂无待审核投稿。"])
        self.client.submit.assert_awaited_once()
