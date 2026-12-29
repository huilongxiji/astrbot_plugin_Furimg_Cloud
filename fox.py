import asyncio
import base64
import json
import shutil
import ssl
import time
from pathlib import Path
from typing import Any

import httpx

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.core import AstrBotConfig

from . import config as plugin_config
from .config import (
    COOKIE_KEEP_SECONDS,
    COOKIE_NAME,
    DEFAULT_BASE_URL,
    FURIMG_QUERY,
    FURIMG_RANDOM,
    FURIMG_SUBMIT,
    MAX_IMAGE_BYTES,
    TYPE_BY_CODE,
    USER_EMAIL_CODE,
    USER_LOGIN,
    USER_LOGIN_TOKEN,
)

Result = tuple[bool, str, dict[str, Any]]


class Huangqiu:
    """煌秋 open_api 客户端：维护 fur_session 登录态，封装兽兽图鉴接口。

    登录态（Cookie、过期时间、login_token）保存在
    数据目录 resources/fi_config/session.json，重启后继续使用。
    """

    def __init__(self):
        self.base_url = DEFAULT_BASE_URL
        self.account: str | None = None
        self.passwd: str | None = None
        self.api_timeout = 30.0
        self.cookie = ""
        self.expires = 0.0
        self.login_token = ""
        self._login_lock = asyncio.Lock()

    # ---------- 配置与本地状态 ----------

    def _state_file(self) -> Path | None:
        data_dir = plugin_config.DATA_DIR
        if data_dir is None:
            return None
        return data_dir / "resources" / "fi_config" / "session.json"

    def load_state(self) -> None:
        """从数据目录载入 Cookie 与 login_token。"""
        path = self._state_file()
        if path is None or not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"煌秋登录态文件读取失败，将重新登录: {e}")
            return
        if not isinstance(data, dict):
            return
        self.cookie = str(data.get("cookie") or "")
        self.expires = float(data.get("expires") or 0)
        self.login_token = str(data.get("login_token") or "")

    def _save_state(self) -> None:
        path = self._state_file()
        if path is None:
            logger.warning("数据目录未初始化，煌秋登录态无法保存")
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "cookie": self.cookie,
                        "expires": self.expires,
                        "login_token": self.login_token,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            path.chmod(0o600)
        except OSError as e:
            logger.error(f"煌秋登录态保存失败: {e}")

    async def read_config(self, config: AstrBotConfig) -> None:
        self.account = (config.get("account") or "").strip() or None
        self.passwd = config.get("password") or None
        base_url = (config.get("base_url") or "").strip()
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")

        timeout_config = config.get("api_timeout", 30.0)
        try:
            timeout_value = float(timeout_config)
        except (ValueError, TypeError):
            timeout_value = 0
        if timeout_value > 0:
            self.api_timeout = timeout_value
        else:
            logger.warning(
                f"API超时时间配置无效（{timeout_config}），使用默认值: 30.0秒"
            )
            self.api_timeout = 30.0

    @property
    def configured(self) -> bool:
        return bool(self.account and self.passwd)

    @property
    def logged_in(self) -> bool:
        return bool(self.cookie) and self.expires > time.time()

    # ---------- HTTP ----------

    async def _send(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        body: dict | None = None,
        with_cookie: bool = True,
    ) -> tuple[httpx.Response | None, dict[str, Any], str]:
        """发一次请求，返回 (响应, JSON, 错误文案)。网络层失败时响应为 None。"""
        try:
            host = httpx.URL(self.base_url).host
        except httpx.InvalidURL:
            return None, {}, "煌秋 API 地址无效，请管理员检查 base_url"
        if not host:
            return None, {}, "煌秋 API 地址无效，请管理员检查 base_url"
        if host.rstrip(".") == "cloud.foxtail.cn":
            return None, {}, (
                f"旧图源已停运，请管理员将 base_url 改为 {DEFAULT_BASE_URL}，"
                "配置煌秋账号后使用 /图鉴账户登录"
            )
        cookies = {COOKIE_NAME: self.cookie} if with_cookie and self.cookie else None
        try:
            async with httpx.AsyncClient(timeout=self.api_timeout, cookies=cookies) as client:
                resp = await client.request(
                    method,
                    self.base_url + path,
                    params=params,
                    json=body,
                )
        except httpx.TimeoutException:
            logger.error(f"煌秋接口超时: {path}")
            return None, {}, "煌秋接口访问超时，请稍后再试"
        except httpx.HTTPError as e:
            logger.error(f"煌秋接口请求失败 {path}: {e}")
            if (
                isinstance(e.__cause__, ssl.SSLCertVerificationError)
                or "CERTIFICATE_VERIFY_FAILED" in str(e)
            ):
                return None, {}, "煌秋接口证书校验失败，请管理员检查 base_url 和服务器证书"
            return None, {}, "煌秋接口请求失败，请查看控制台输出"
        try:
            data = resp.json()
        except ValueError:
            logger.error(f"煌秋接口返回非 JSON {path}: HTTP {resp.status_code}")
            return resp, {}, f"煌秋接口返回异常（HTTP {resp.status_code}）"
        if not isinstance(data, dict):
            return resp, {}, f"煌秋接口返回异常（HTTP {resp.status_code}）"
        msg = str(data.get("message") or data.get("detail") or "")
        return resp, data, msg

    def _apply_login(self, resp: httpx.Response, data: dict[str, Any]) -> bool:
        value = resp.cookies.get(COOKIE_NAME)
        if not value:
            logger.error("煌秋登录成功，但响应里没有 fur_session")
            return False
        keep = COOKIE_KEEP_SECONDS
        for header in resp.headers.get_list("set-cookie"):
            if f"{COOKIE_NAME}=" not in header:
                continue
            for part in header.split(";"):
                item = part.strip()
                if item.lower().startswith("max-age="):
                    try:
                        keep = int(item.split("=", 1)[1])
                    except ValueError:
                        pass
        self.cookie = value
        self.expires = time.time() + keep
        if data.get("login_token"):
            self.login_token = str(data["login_token"])
        self._save_state()
        return True

    def _clear_cookie(self) -> None:
        self.cookie = ""
        self.expires = 0.0
        self._save_state()

    async def _api(
        self, method: str, path: str, *, params=None, body=None
    ) -> tuple[bool, dict[str, Any], str]:
        """需登录的接口调用：Cookie 过期或 401 时用 login_token 自动重登一次。"""
        if not self.logged_in:
            ok, msg = await self.login_auto()
            if not ok:
                return False, {}, msg
        for attempt in range(2):
            resp, data, msg = await self._send(method, path, params=params, body=body)
            if resp is None:
                return False, {}, msg
            if resp.status_code == 401 and attempt == 0:
                logger.warning("煌秋登录态失效，尝试用登录令牌重新登录")
                self._clear_cookie()
                ok, login_msg = await self.login_auto()
                if not ok:
                    return False, {}, login_msg
                continue
            if resp.status_code == 403:
                return False, data, msg or "插件账号没有煌秋 API 权限，请联系开发者"
            if data.get("ok"):
                return True, data, msg
            return False, data, msg or "未知错误"
        return False, {}, "煌秋登录态失效，请管理员使用 /图鉴账户登录 重新登录"

    # ---------- 账户 ----------

    async def send_email_code(self) -> tuple[bool, str]:
        """让煌秋把登录验证码发到账号绑定的 QQ 邮箱。"""
        if not self.configured:
            return False, "未配置煌秋账号或密码"
        resp, data, msg = await self._send(
            "POST",
            USER_EMAIL_CODE,
            body={"account": self.account, "password": self.passwd},
            with_cookie=False,
        )
        if resp is None or not data.get("ok"):
            return False, msg or "验证码发送失败"
        return True, f"验证码已发送至 {data.get('email') or '账号绑定邮箱'}"

    async def login(self, email_code: str = "") -> tuple[bool, str]:
        """登录：给了 email_code 用验证码，否则用已保存的 login_token。"""
        if not self.configured:
            return False, "未配置煌秋账号或密码"
        body: dict[str, str] = {"account": self.account, "password": self.passwd}
        if email_code:
            body["email_code"] = email_code.strip()
        elif self.login_token:
            body["login_token"] = self.login_token
        else:
            return False, "还没有登录令牌，请管理员使用 /图鉴账户登录 完成验证码登录"

        resp, data, msg = await self._send(
            "POST", USER_LOGIN, body=body, with_cookie=False
        )
        if resp is None or not data.get("ok"):
            return False, msg or "登录失败"
        if not self._apply_login(resp, data):
            return False, "登录成功，但没有拿到登录 Cookie"
        logger.info(f"煌秋账户 {self.account} 登录成功")
        if not self.login_token:
            ok, token_msg = await self.refresh_login_token()
            if not ok:
                logger.warning(f"登录令牌获取失败，下次将无法自动登录: {token_msg}")
        return True, "登录成功"

    async def login_auto(self) -> tuple[bool, str]:
        """有有效 Cookie 直接返回，否则用 login_token 换新 Cookie。"""
        async with self._login_lock:
            if self.logged_in:
                return True, "客户端已登录"
            if not self.configured:
                return False, "请管理员先配置煌秋账号和密码，发送 /图鉴账户注册 查看步骤"
            return await self.login()

    async def refresh_login_token(self) -> tuple[bool, str]:
        """重新生成 login_token（旧令牌作废）。"""
        if not self.logged_in:
            return False, "未登录，无法更新登录令牌"
        resp, data, msg = await self._send("POST", USER_LOGIN_TOKEN)
        if resp is None or not data.get("ok") or not data.get("login_token"):
            return False, msg or "登录令牌更新失败"
        self.login_token = str(data["login_token"])
        self._save_state()
        return True, "登录令牌已更新"

    # ---------- 兽兽图鉴 ----------

    async def random(self) -> Result:
        ok, data, msg = await self._api("GET", FURIMG_RANDOM)
        return ok, msg, data.get("item") or {}

    async def query(self, model: int, data: str = "", type: str | None = None) -> Result:
        """model 0 按名称（data 空则随机）/ 1 按 sid；type 留空不限类型。"""
        params = {"model": str(model), "data": data}
        if type is not None:
            params["type"] = type
        ok, body, msg = await self._api("GET", FURIMG_QUERY, params=params)
        return ok, msg, body.get("item") or {}

    async def submit(self, payload: dict) -> tuple[bool, str]:
        """把本地已审核通过的投稿提交到煌秋（煌秋侧默认进入待审核）。"""
        data_dir = plugin_config.DATA_DIR
        if data_dir is None:
            return False, "无法读取数据存储路径，数据路径未初始化"
        img_type = TYPE_BY_CODE.get(str(payload.get("type")))
        if not img_type:
            return False, f"投稿类型无效: {payload.get('type')}"
        try:
            content = (data_dir / str(payload["path"])).read_bytes()
        except (KeyError, OSError) as e:
            return False, f"投稿图片读取失败: {e}"
        if len(content) > MAX_IMAGE_BYTES:
            return False, "图片超过 15MB 限制"
        ok, data, msg = await self._api(
            "POST",
            FURIMG_SUBMIT,
            body={
                "furry_name": str(payload.get("name") or ""),
                "img_type": img_type,
                "image_base64": base64.b64encode(content).decode("ascii"),
                "message": str(payload.get("suggest") or ""),
            },
        )
        if ok:
            number = f"（煌秋编号 #{data['id']}）" if data.get("id") is not None else ""
            return True, (msg or "已提交到煌秋，等待平台审核") + number
        return False, msg

    @staticmethod
    def build_message(result: Result, mode: str) -> list:
        """把一条查询结果组成消息链。"""
        ok, msg, item = result
        if not ok or not item:
            return [Comp.Plain(msg or "没有查询到图片")]
        chain = [
            Comp.Plain("======兽兽图鉴======\n"),
            Comp.Plain(f"名称: {item.get('furry_name') or ''}\n"),
            Comp.Plain(f"SID: {item.get('id')}\n"),
            Comp.Plain(f"类型: {item.get('img_type') or ''}\n"),
            Comp.Plain(f"搜索方式: 【{mode}】\n"),
            Comp.Plain(f"热度: {item.get('heat', 0)}\n"),
            Comp.Plain(f"留言: {item.get('message') or '无'}\n"),
        ]
        if item.get("image"):
            chain.append(Comp.Image.fromURL(item["image"]))
        else:
            chain.append(Comp.Plain("（图片链接生成失败）\n"))
        chain.append(Comp.Plain("======FurBot======"))
        return chain


class Image_Upload_Data_Process:
    def __init__(self):
        self._upload_lock = asyncio.Lock()

    @staticmethod
    def image_error(src: Path) -> str:
        """预览和确认时都检查图片，避免缓存失效后仍然入队。"""
        try:
            if not src.is_file():
                return "图片不可用，请重新发送"
            size = src.stat().st_size
        except OSError:
            return "图片读取失败，请重新发送"
        if size == 0:
            return "图片为空，请重新发送"
        if size > MAX_IMAGE_BYTES:
            return "图片超过 15 MB，请压缩后重新发送"
        return ""

    async def save(self, data: dict) -> bool:
        """
        投稿数据保存方式
        """
        data_dir: Path | None = plugin_config.DATA_DIR
        if data_dir is None:
            logger.error("数据保存功能异常，数据路径未初始化")
            return False

        src_raw = data.get("path")
        if not src_raw:
            logger.error("数据保存功能异常，图片数据路径为空")
            return False
        src = Path(src_raw)
        if error := self.image_error(src):
            logger.error(f"投稿保存失败：{error}")
            return False

        ext = src.suffix.lower() or ".jpg"

        upload_root = data_dir / "resources" / "upload"
        user_data_dir = upload_root / "user_data"
        images_dir = upload_root / "images"

        async with self._upload_lock:
            try:
                user_data_dir.mkdir(parents=True, exist_ok=True)
                images_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                logger.error(f"数据保存功能异常：创建上传目录异常 {e}")
                return False

            existing_ids: list[int] = []
            for p in user_data_dir.glob("*.json"):
                if p.stem.isdigit():
                    existing_ids.append(int(p.stem))
            next_id = (max(existing_ids) + 1) if existing_ids else 1

            dst_image = images_dir / f"{next_id}{ext}"
            dst_json = user_data_dir / f"{next_id}.json"

            # Defensive: if a file with this id somehow already exists, bump
            # forward until we find a free pair. Should not normally fire
            # because of the scan above, but protects against orphan images.
            while dst_image.exists() or dst_json.exists():
                next_id += 1
                dst_image = images_dir / f"{next_id}{ext}"
                dst_json = user_data_dir / f"{next_id}.json"

            try:
                rel_image = dst_image.relative_to(data_dir).as_posix()
            except ValueError as e:
                logger.error(f"图片保存失败：无法计算相对路径 {e}")
                return False

            payload = dict(data)
            payload["id"] = next_id
            payload["path"] = rel_image
            payload["code"] = 0

            try:
                # 适配器返回的路径可能指向共享缓存，不能移走原文件。
                shutil.copyfile(src, dst_image)
                dst_json.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception as e:
                logger.error(f"用户上传数据存储过程异常: {e}")
                for partial in (dst_json, dst_image):
                    try:
                        partial.unlink(missing_ok=True)
                    except Exception as cleanup_err:
                        logger.warning(f"清理投稿文件失败: {cleanup_err}")
                return False

        logger.info(
            f"兽兽图鉴投稿数据已保存：id={next_id} json={dst_json} image={dst_image}"
        )
        return True


huangqiu = Huangqiu()
"""煌秋 open_api 客户端（登录态 + 兽兽图鉴）"""

I_U_D_P = Image_Upload_Data_Process()
"""图片上传落盘实现（持有跨调用共享的 asyncio.Lock，必须以单例使用）"""
