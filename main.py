import json
import re
from pathlib import Path

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools, register
from astrbot.core import AstrBotConfig
from astrbot.core.utils.session_waiter import (
    SessionController,
    session_waiter,
)

from . import config as plugin_config
from .config import MESSAGE_MAX_LEN, TYPE_BY_CODE
from .fox import I_U_D_P, huangqiu


@register(
    "astrbot_plugin_Furimg_Cloud",
    "huilongxiji",
    "煌秋兽兽图鉴对接插件",
    "2.0.0"
)
class FoxPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config

        logger.info("正在初始化兽兽图鉴插件...")

        # 设置数据目录为AstrBot官方推荐的数据存储路径
        # 通过StarTools获取官方数据存储路径
        try:
            data_dir = StarTools.get_data_dir(plugin_config.PLUGIN_NAME)
            logger.info(f"兽兽图鉴插件数据目录: {data_dir}")

            # 修改常量模块中的DATA_DIR
            plugin_config.DATA_DIR = data_dir

            # 确保目录存在
            data_dir.mkdir(parents=True, exist_ok=True)

            # 确保资源目录存在并初始化资源文件
            self._ensure_resource_files(data_dir)
        except Exception as e:
            logger.error(f"设置数据目录失败: {e}")
            # 创建临时目录作为备用
            fallback_dir = Path(__file__).parent / "temp_data"
            fallback_dir.mkdir(exist_ok=True)
            plugin_config.DATA_DIR = fallback_dir
            logger.warning(f"使用临时目录作为备用: {fallback_dir}")

            # 同样为临时目录准备资源文件
            self._ensure_resource_files(fallback_dir)

    def _ensure_resource_files(self, data_dir: Path) -> None:
        """
        确保数据目录存在必要的资源文件夹和子目录。

        Args:
            data_dir: 数据目录路径
        """
        try:
            # 创建必要的子目录
            resources_dir = data_dir / "resources"
            resources_dir.mkdir(exist_ok=True)

            # 创建账户信息储存目录
            config_dir = resources_dir / "fi_config"
            config_dir.mkdir(exist_ok=True)

            # 创建用于存放投稿数据的目录
            upload_dir = resources_dir / "upload"
            upload_dir.mkdir(exist_ok=True)

            # 创建用于存放投稿图片的目录 (upload)
            images_dir = upload_dir / "images"
            images_dir.mkdir(exist_ok=True)

            # 创建投稿数据的目录
            user_data_dir = upload_dir / "user_data"
            user_data_dir.mkdir(exist_ok=True)

            # 创建调试目录
            debug_dir = data_dir / "debug"
            debug_dir.mkdir(exist_ok=True)

        except Exception as e:
            logger.error(f"准备资源文件时出错: {e}")
            import traceback

            logger.error(f"错误详情: {traceback.format_exc()}")

    async def initialize(self):
        """载入配置与本地登录态；开启自动登录时用登录令牌换 Cookie。"""
        await huangqiu.read_config(config=self.config)
        huangqiu.load_state()

        if not self.config.get("auto_login", False):
            return
        if not huangqiu.configured:
            logger.warning("未配置煌秋账号或密码，跳过自动登录")
            return
        ok, msg = await huangqiu.login_auto()
        if ok:
            logger.info(f"煌秋账户自动登录成功: {msg}")
        else:
            logger.warning(f"煌秋账户自动登录失败: {msg}")

    @staticmethod
    def _arg(message_str: str, command: str) -> str:
        """取指令后的参数文本。"""
        match = re.search(rf"^{command}\s*(.*)$", message_str or "", re.S)
        return match.group(1).strip() if match else ""

    @filter.command("随机兽图")
    async def fox_random_furry(self, event: AstrMessageEvent):
        """随机获取一张兽图"""
        logger.info("<兽兽图鉴>[随机兽图:-->随机查询]")
        result = await huangqiu.random()
        yield event.chain_result(huangqiu.build_message(result, "随机搜索"))

    @filter.command("来只")
    async def fox_laizhi(self, event: AstrMessageEvent):
        """根据 sid 或名称获取图片，不限类型"""
        text = self._arg(event.message_str, "来只")
        if not text:
            yield event.plain_result(
                "<缺少参数>\n"
                "请携带参数使用哦\n"
                "例如:\n"
                "/来只 123  或  /来只 名称\n"
                "“来只”后面的sid或者名称需要用空格隔开"
            )
            return
        if text.isdigit():
            logger.info(f"<兽兽图鉴>[来只:-->SID精确查询]: {text}")
            result = await huangqiu.query(model=1, data=text)
            mode = "sid搜索"
        else:
            logger.info(f"<兽兽图鉴>[来只:-->名称模糊查询]: {text}")
            result = await huangqiu.query(model=0, data=text)
            mode = "名称搜索"
        yield event.chain_result(huangqiu.build_message(result, mode))

    @filter.command("来只毛")
    async def fox_laizhimao(self, event: AstrMessageEvent):
        """按名称查询毛毛照片，不携带名称则随机"""
        text = self._arg(event.message_str, "来只毛")
        logger.info(f"<兽兽图鉴>[来只毛:-->毛毛照片查询]: {text}")
        result = await huangqiu.query(model=0, data=text, type="1")
        yield event.chain_result(
            huangqiu.build_message(result, "名称搜索" if text else "随机搜索")
        )

    @filter.command("来只兽")
    async def fox_laizhishou(self, event: AstrMessageEvent):
        """按名称查询自设稿件（兽兽插画），不携带名称则随机"""
        text = self._arg(event.message_str, "来只兽")
        logger.info(f"<兽兽图鉴>[来只兽:-->自设稿件查询]: {text}")
        result = await huangqiu.query(model=0, data=text, type="0")
        yield event.chain_result(
            huangqiu.build_message(result, "名称搜索" if text else "随机搜索")
        )

    @filter.command("图鉴账户注册")
    async def fox_zhuce(self, event: AstrMessageEvent):
        """说明如何注册煌秋账号"""
        yield event.plain_result(
            "兽兽图鉴账号需在煌秋注册：\n"
            "1. 联系开发者（QQ：3119936551）；或搜索「煌秋」官机，把它拉入当前群聊后，使用官机的注册指令注册。\n"
            "2. 注册时请联系开发者申请权限。\n"
            "注册并开通权限后才可以上传投稿，不注册只能看图哦~"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("图鉴账户验证码")
    async def fox_chack_image(self, event: AstrMessageEvent):
        """让煌秋把登录验证码发到插件账号绑定的 QQ 邮箱"""
        if not await self._is_audit_group(event):
            yield event.plain_result("当前群聊无权限使用此指令")
            return
        ok, msg = await huangqiu.send_email_code()
        yield event.plain_result(msg if ok else f"验证码发送失败：{msg}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("图鉴账户登录")
    async def fox_login(self, event: AstrMessageEvent):
        """煌秋账户登录：先尝试登录令牌，失败则走邮件验证码"""
        if not await self._is_audit_group(event):
            yield event.plain_result("当前群聊无权限使用此指令")
            return
        if not huangqiu.configured:
            yield event.plain_result(
                "未配置煌秋账号或密码！\n"
                "请在插件配置中填写：\n"
                "- account: 煌秋账号（需开发者及以上身份）\n"
                "- password: 煌秋账号密码"
            )
            return

        if huangqiu.login_token:
            ok, msg = await huangqiu.login()
            if ok:
                yield event.plain_result("登录成功（已使用登录令牌）")
                return
            yield event.plain_result(f"登录令牌登录失败：{msg}\n改用邮件验证码登录")

        ok, msg = await huangqiu.send_email_code()
        if not ok:
            yield event.plain_result(f"验证码发送失败：{msg}")
            return
        yield event.plain_result(
            f"{msg}\n请在 5 分钟内发送邮件里的 6 位验证码，如需退出请输入「退出」"
        )

        @session_waiter(timeout=300, record_history_chains=False)
        async def code_waiter(controller: SessionController, event: AstrMessageEvent):
            user_msg = (event.message_str or "").strip()
            if user_msg == "退出":
                await event.send(event.plain_result("已退出登录流程"))
                controller.stop()
                return
            if not user_msg.isdigit():
                await event.send(event.plain_result("请发送纯数字验证码，或输入「退出」"))
                controller.keep(timeout=300, reset_timeout=True)
                return
            ok, login_msg = await huangqiu.login(email_code=user_msg)
            if ok:
                tip = "，下次可自动登录" if huangqiu.login_token else "，但登录令牌获取失败，下次需重新验证"
                await event.send(event.plain_result(f"登录成功{tip}"))
                controller.stop()
                return
            await event.send(event.plain_result(f"登录失败：{login_msg}"))
            if "错误" in login_msg and "剩余" in login_msg:
                controller.keep(timeout=300, reset_timeout=True)
                return
            controller.stop()

        try:
            await code_waiter(event)
        except TimeoutError:
            yield event.plain_result("等待验证码超时，已结束登录流程")
        except Exception as e:
            logger.error(f"登录流程出错: {e}")
            yield event.plain_result("发生错误，请联系开发者: " + str(e))
        finally:
            event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("图鉴账户更新登录令牌")
    async def fox_updata_token(self, event: AstrMessageEvent):
        """重新生成煌秋登录令牌"""
        if not await self._is_audit_group(event):
            yield event.plain_result("当前群聊无权限使用此指令")
            return
        ok, msg = await huangqiu.login_auto()
        if not ok:
            yield event.plain_result(f"未登录：{msg}")
            return
        ok, msg = await huangqiu.refresh_login_token()
        yield event.plain_result(msg if ok else f"令牌更新失败：{msg}")

    @filter.command("图片投稿")
    async def fox_upload_image(self, event: AstrMessageEvent):
        """兽兽图鉴图片投稿（先存本地，管理员审核后提交到煌秋）"""
        try:
            if plugin_config.DATA_DIR is None:
                logger.warning("兽兽图鉴数据目录未初始化，无法进行上传记录")
                yield event.plain_result("数据目录未初始化，无法进行上传记录")
                return

            # 检查账号密码是否已配置
            if not huangqiu.configured:
                yield event.plain_result(
                    "插件未配置煌秋账号，暂不能投稿。\n"
                    "请管理员在插件配置中填写 account / password。"
                )
                return

            # 检查账户登录状态
            ok, login_msg = await huangqiu.login_auto()
            if not ok:
                logger.warning(f"触发上传时未登录煌秋: {login_msg}")
                yield event.plain_result(f"插件未登录煌秋：{login_msg}")
                return

            yield event.plain_result("开始投稿流程，可随时发送「退出」结束问答。")

            fox_upload_data: dict[str, str | None] = {
                "name": None,
                "type": None,
                "suggest": None,
                "path": None,
            }
            current_step = [0]
            retry_count = [0]
            awaiting_confirm = [False]
            max_retries = 3
            sess_timeout = 120

            type_labels = [TYPE_BY_CODE[k] for k in ("0", "1", "2")]

            async def send_preview_and_ask_confirm(
                controller: SessionController,
                ev: AstrMessageEvent,
                data: dict[str, str | None],
            ) -> None:
                """整理最终上传决策"""
                t_label = type_labels[int(data["type"] or "0")]
                raw_suggest = data.get("suggest")
                if raw_suggest is None:
                    suggest_display = "未知"
                elif str(raw_suggest).strip() == "":
                    suggest_display = "无"
                else:
                    suggest_display = str(raw_suggest).strip()
                path_display = data.get("path") or ""

                await ev.send(
                    ev.chain_result(
                        [
                            Comp.Plain("采集完成，请确认以下内容：\n"),
                            Comp.Plain(f"投稿类型: {t_label}\n"),
                            Comp.Plain(f"设定名称: {data.get('name') or ''}\n"),
                            Comp.Plain(f"留言: {suggest_display}\n"),
                            Comp.Image.fromFileSystem(f"{path_display}"),
                        ]
                    )
                )
                await ev.send(
                    ev.plain_result(
                        "请回复「确认」开始上传，或回复「取消」放弃本次投稿。"
                    )
                )
                controller.keep(timeout=sess_timeout, reset_timeout=True)

            async def do_upload_and_stop(
                controller: SessionController,
                ev: AstrMessageEvent,
                data: dict[str, str | None],
            ) -> None:
                """提交上传并返回状态"""
                status = await I_U_D_P.save(data=data)
                if status:
                    await ev.send(ev.plain_result("上传成功，感谢投稿！"))
                else:
                    await ev.send(ev.plain_result("数据保存异常，请联系管理员"))
                controller.stop()

            # questions = [
            #     {
            #         "key": "type",  # 本步通过后写入 fox_upload_data[key]
            #         "prompt": "（发给用户的题干，str）",
            #         "kind": "text",  # 文本类：读 event.message_str 为 raw → validator(raw) → 再 normalize(raw) 得到落库字符串
            #         "validator": "<callable，入参 str，原始输入是否合法>",
            #         "normalize": "<callable，入参 str，落库用；本插件 text 步均有>",
            #         "conditional": null  # Python 中为 None：必问；若填函数 (fox_upload_data)->bool 且返回 false，则整题跳过不问
            #     },
            #     {
            #         "key": "path",
            #         "prompt": "（发给用户的题干，str）",
            #         "kind": "image",  # 图片类：从消息链取首张 Comp.Image 转本地 path；validator(path|null)；不写 normalize（null）
            #         "validator": "<callable，入参 path 或 None（解析失败），是否视为合法>",
            #         "normalize": null,
            #         "conditional": null
            #     }
            # ]

            questions = [
                {
                    "key": "type",
                    "prompt": (
                        "请输入投稿类型：\n"
                        "[0: 自设稿件 / 1: 毛毛照片 / 2: 官方设定]\n"
                        "（请发送纯数字 0、1 或 2）"
                    ),
                    "kind": "text",
                    "validator": lambda x: x.strip() in {"0", "1", "2"},
                    "normalize": lambda x: x.strip(),
                    "conditional": None,
                },
                {
                    "key": "name",
                    "prompt": "请输入设定名称：（纯文字）",
                    "kind": "text",
                    "validator": lambda x: x.strip() != "",
                    "normalize": lambda x: x.strip(),
                    "conditional": None,
                },
                {
                    "key": "suggest",
                    "prompt": (
                        "是否需要留言？\n"
                        "不需要请回复「无」；"
                        f"若需要请直接发送留言全文（纯文字，最多 {MESSAGE_MAX_LEN} 字）。"
                    ),
                    "kind": "text",
                    "validator": lambda x: x.strip() != ""
                    and len(x.strip()) <= MESSAGE_MAX_LEN,
                    "normalize": lambda x: "" if x.strip() == "无" else x.strip(),
                    "conditional": None,
                },
                {
                    "key": "path",
                    "prompt": "请仅发送一张要投稿的图片（不要附带多余文字）：",
                    "kind": "image",
                    "validator": lambda img_path: img_path is not None,
                    "normalize": None,
                    "conditional": None,
                },
            ]

            async def prompt_next_question(
                controller: SessionController,
                ev: AstrMessageEvent,
                next_index: int,
            ) -> bool:
                """循环发送提示"""
                while next_index < len(questions):
                    q_meta = questions[next_index]
                    if q_meta["conditional"] and not q_meta["conditional"](
                        fox_upload_data
                    ):
                        key = q_meta["key"]
                        fox_upload_data[key] = None
                        next_index += 1
                        current_step[0] = next_index
                        retry_count[0] = 0
                        continue
                    current_step[0] = next_index
                    retry_count[0] = 0
                    await ev.send(ev.plain_result(q_meta["prompt"]))
                    controller.keep(timeout=sess_timeout, reset_timeout=True)
                    return False
                current_step[0] = next_index
                awaiting_confirm[0] = True
                retry_count[0] = 0
                await send_preview_and_ask_confirm(controller, ev, fox_upload_data)
                return True

            @session_waiter(timeout=sess_timeout, record_history_chains=False)
            async def upload_waiter(
                controller: SessionController,
                event: AstrMessageEvent
            ):
                user_msg = event.message_str or ""
                message_chain = event.get_messages()

                if user_msg.strip() == "退出":
                    await event.send(event.plain_result("已退出上传流程"))
                    controller.stop()
                    return

                if awaiting_confirm[0]:
                    text = user_msg.strip()
                    if text == "确认":
                        await do_upload_and_stop(controller, event, fox_upload_data)
                        return
                    if text == "取消":
                        await event.send(event.plain_result("已取消本次上传。"))
                        controller.stop()
                        return
                    retry_count[0] += 1
                    if retry_count[0] >= max_retries:
                        await event.send(
                            event.plain_result(
                                f"已连续错误超过 {max_retries} 次，已退出上传流程。"
                            )
                        )
                        controller.stop()
                        return
                    left = max_retries - retry_count[0]
                    await event.send(
                        event.plain_result(
                            f"请回复「确认」或「取消」，还剩 {left} 次机会。"
                        )
                    )
                    controller.keep(timeout=sess_timeout, reset_timeout=True)
                    return

                if current_step[0] >= len(questions):
                    await event.send(event.plain_result("上传流程已结束"))
                    controller.stop()
                    return

                q_meta = questions[current_step[0]]

                value: str | None = None
                valid = False
                if q_meta["kind"] == "text":
                    raw_text = user_msg
                    normalize = q_meta.get("normalize")
                    if callable(normalize):
                        value_candidate = normalize(raw_text)
                    else:
                        value_candidate = raw_text
                    valid = bool(q_meta["validator"](raw_text))
                    if valid:
                        value = (
                            value_candidate
                            if isinstance(value_candidate, str)
                            else str(value_candidate)
                        )
                else:
                    for comp in message_chain:
                        if isinstance(comp, Comp.Image):
                            try:
                                value = await comp.convert_to_file_path()
                            except Exception as ex:
                                logger.warning(f"图片解析失败: {ex}")
                                value = None
                            break
                    valid = bool(q_meta["validator"](value))
                    extraneous_plain = False
                    for comp in message_chain:
                        if isinstance(comp, Comp.Plain) and (comp.text or "").strip():
                            extraneous_plain = True
                            break
                    if extraneous_plain and valid:
                        valid = False
                        value = None

                if not valid:
                    retry_count[0] += 1
                    if retry_count[0] >= max_retries:
                        await event.send(
                            event.plain_result(
                                f"已连续错误超过 {max_retries} 次，已退出上传流程。"
                            )
                        )
                        controller.stop()
                        return
                    left = max_retries - retry_count[0]
                    hint = (
                        "请按提示发送纯文本"
                        if q_meta["kind"] == "text"
                        else "请仅发送一张图片（不要附带文字）"
                    )
                    await event.send(
                        event.plain_result(f"{hint}，还剩 {left} 次机会。")
                    )
                    controller.keep(timeout=sess_timeout, reset_timeout=True)
                    return

                key = q_meta["key"]
                fox_upload_data[key] = value
                next_idx = current_step[0] + 1

                if await prompt_next_question(controller, event, next_idx):
                    return

            try:
                yield event.plain_result(questions[0]["prompt"])
                await upload_waiter(event)
            except TimeoutError:
                yield event.plain_result(
                    f"等待时间超过 {sess_timeout} 秒，上传流程已自动结束。"
                )
            except Exception as e:
                yield event.plain_result("发生错误，请联系开发者: " + str(e))
            finally:
                event.stop_event()
        except Exception as e:
            logger.error("图片上传功能异常: " + str(e))

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("本地审核")
    async def fox_shenhe(self, event: AstrMessageEvent):
        """本地投稿审核：同意后提交到煌秋"""
        if not await self._is_audit_group(event):
            yield event.plain_result("当前群聊无权限使用此指令")
            return
        try:
            data_dir: Path | None = plugin_config.DATA_DIR
            if data_dir is None:
                yield event.plain_result("数据目录未初始化，无法整理审核数据")
                return

            # 检查账号密码是否已配置
            if not huangqiu.configured:
                yield event.plain_result(
                    "插件未配置煌秋账号，暂不能投稿。\n"
                    "请管理员在插件配置中填写 account / password。"
                )
                return

            # 检查账户登录状态
            ok, login_msg = await huangqiu.login_auto()
            if not ok:
                logger.warning(f"触发审核时未登录煌秋: {login_msg}")
                yield event.plain_result(f"插件未登录煌秋：{login_msg}")
                return

            user_data_dir = data_dir / "resources" / "upload" / "user_data"

            sess_timeout = 60
            max_retries = 3
            current_idx = [0]
            retry_count = [0]
            pending_files: list[Path] = []
            type_labels = [TYPE_BY_CODE[k] for k in ("0", "1", "2")]

            # Scan once at start; new uploads added during this session are
            # intentionally not picked up to keep behavior predictable.
            for p in sorted(user_data_dir.glob("*.json")):
                if not p.stem.isdigit():
                    continue
                try:
                    payload_probe = json.loads(p.read_text(encoding="utf-8"))
                except Exception as e:
                    logger.warning(f"审核扫描跳过 {p.name}: {e}")
                    continue
                if payload_probe.get("code") == 0:
                    pending_files.append(p)
            pending_files.sort(key=lambda fp: int(fp.stem))

            if not pending_files:
                yield event.plain_result("暂无待审核投稿。")
                return

            def load_payload(fp: Path) -> dict | None:
                try:
                    return json.loads(fp.read_text(encoding="utf-8"))
                except Exception as e:
                    logger.warning(f"审核读取 {fp.name} 失败: {e}")
                    return None

            def write_payload(fp: Path, payload: dict) -> bool:
                try:
                    fp.write_text(
                        json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    return True
                except Exception as e:
                    logger.error(f"审核回写 {fp.name} 失败: {e}")
                    return False

            def build_preview_chain(payload: dict, idx: int, total: int) -> list:
                t_raw = payload.get("type")
                try:
                    t_label = type_labels[int(str(t_raw or "0"))]
                except (ValueError, IndexError):
                    t_label = "未知"
                suggest_raw = payload.get("suggest")
                suggest_display = (
                    "无"
                    if not str(suggest_raw or "").strip()
                    else str(suggest_raw).strip()
                )
                img_abs = str(data_dir / str(payload.get("path") or ""))
                return [
                    Comp.Plain(f"待审核 ({idx + 1}/{total})\n"),
                    Comp.Plain(f"ID: {payload.get('id')}\n"),
                    Comp.Plain(f"投稿类型: {t_label}\n"),
                    Comp.Plain(f"设定名称: {payload.get('name') or ''}\n"),
                    Comp.Plain(f"留言: {suggest_display}\n"),
                    Comp.Image.fromFileSystem(img_abs),
                ]

            async def advance_or_finish(
                controller: SessionController, ev: AstrMessageEvent
            ) -> None:
                """Show the next pending entry or end the session."""
                while current_idx[0] < len(pending_files):
                    fp = pending_files[current_idx[0]]
                    payload = load_payload(fp)
                    if payload is None:
                        await ev.send(ev.plain_result(f"{fp.name} 读取异常，已跳过"))
                        current_idx[0] += 1
                        continue
                    await ev.send(
                        ev.chain_result(
                            build_preview_chain(
                                payload, current_idx[0], len(pending_files)
                            )
                        )
                    )
                    await ev.send(
                        ev.plain_result(
                            "请回复「同意」或「拒绝」处理本条（「退出」结束）。"
                        )
                    )
                    retry_count[0] = 0
                    controller.keep(timeout=sess_timeout, reset_timeout=True)
                    return
                await ev.send(ev.plain_result("审核完毕，没有更多待审核投稿。"))
                controller.stop()

            yield event.plain_result(
                f"开始审核流程（共 {len(pending_files)} 条待审核），"
                "可随时发送「退出」结束。"
            )

            # Find the first valid entry to display before the waiter starts.
            # while-else: if every candidate fails to load, the else branch
            # exits the command without ever entering the waiter.
            while current_idx[0] < len(pending_files):
                fp = pending_files[current_idx[0]]
                first = load_payload(fp)
                if first is None:
                    yield event.plain_result(f"{fp.name} 读取异常，已跳过")
                    current_idx[0] += 1
                    continue
                yield event.chain_result(
                    build_preview_chain(first, current_idx[0], len(pending_files))
                )
                yield event.plain_result(
                    "请回复「同意」或「拒绝」处理本条（「退出」结束）。"
                )
                break
            else:
                yield event.plain_result("没有可用的待审核投稿。")
                return

            @session_waiter(timeout=sess_timeout, record_history_chains=False)
            async def shenhe_waiter(
                controller: SessionController, event: AstrMessageEvent
            ):
                msg = (event.message_str or "").strip()

                if msg == "退出":
                    await event.send(event.plain_result("已退出审核流程"))
                    controller.stop()
                    return

                if msg not in ("同意", "拒绝"):
                    retry_count[0] += 1
                    if retry_count[0] >= max_retries:
                        await event.send(
                            event.plain_result(
                                f"已连续错误超过 {max_retries} 次，已退出审核流程。"
                            )
                        )
                        controller.stop()
                        return
                    left = max_retries - retry_count[0]
                    await event.send(
                        event.plain_result(
                            f"请回复「同意」或「拒绝」，还剩 {left} 次机会。"
                        )
                    )
                    controller.keep(timeout=sess_timeout, reset_timeout=True)
                    return

                fp = pending_files[current_idx[0]]
                payload = load_payload(fp)
                if payload is None:
                    await event.send(event.plain_result(f"{fp.name} 读取异常，已跳过"))
                else:
                    # Only persist when the entry's state actually changed:
                    # 同意 + image_upload success -> code=1, write back
                    # 同意 + image_upload failed  -> keep code=0, no write
                    #                                (entry resurfaces next session)
                    # 拒绝                         -> code=2, write back
                    should_persist = False
                    if msg == "同意":
                        try:
                            success, display = await huangqiu.submit(payload)
                        except Exception as e:
                            logger.error(f"image_upload 调用异常: {e}")
                            success, display = False, f"提交时发生异常: {e}"
                        await event.send(event.plain_result(display or "已处理该投稿"))
                        if success:
                            payload["code"] = 1
                            should_persist = True
                    else:
                        await event.send(event.plain_result("已拒绝该投稿"))
                        payload["code"] = 2
                        should_persist = True

                    if should_persist and not write_payload(fp, payload):
                        await event.send(
                            event.plain_result(
                                f"状态保存失败：{fp.name}（请检查磁盘权限）"
                            )
                        )

                current_idx[0] += 1
                await advance_or_finish(controller, event)

            try:
                await shenhe_waiter(event)
            except TimeoutError:
                yield event.plain_result(
                    f"等待时间超过 {sess_timeout} 秒，自动结束审核流程。"
                )
            except Exception as e:
                yield event.plain_result("发生错误，请联系开发者反馈错误: " + str(e))
            finally:
                event.stop_event()
        except Exception as e:
            logger.error("审核流程出错: " + str(e))

    async def _is_audit_group(self, event: AstrMessageEvent) -> bool:
        """事件是否来自配置中的审核群（group_shenhe）。

        私聊一律不视为审核群；group_shenhe 为空时也一律拒绝（强制要求显式
        配置可信任的群，避免新装环境下敏感命令被默认放开）。
        """
        if event.is_private_chat():
            return False
        audit_groups = [str(g) for g in (self.config.get("group_shenhe", []) or [])]
        return str(event.get_group_id() or "") in audit_groups

    async def terminate(self):
        """可选择实现异步的插件销毁方法，当插件被卸载/停用时会调用。"""
        pass
