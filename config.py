from pathlib import Path

# 煌秋 open_api 默认根地址，可在插件配置 base_url 中覆盖
DEFAULT_BASE_URL = "https://qqbot.fur-bot.com"

# 兽兽图鉴
FURIMG_RANDOM = "/api/v1/furimg/random"
FURIMG_QUERY = "/api/v1/furimg/query"
FURIMG_SUBMIT = "/api/v1/furimg/submit"

# 账户
USER_EMAIL_CODE = "/api/v1/user/email_code"
USER_LOGIN = "/api/v1/user/login"
USER_LOGIN_TOKEN = "/api/v1/user/login_token"

# 登录 Cookie 名；服务端会话约 30 天，Set-Cookie 未写 Max-Age 时按此记录本地过期时间
COOKIE_NAME = "fur_session"
COOKIE_KEEP_SECONDS = 30 * 24 * 60 * 60

# 图片类型码，与煌秋 query 接口的 type 一致
TYPE_BY_CODE = {
    "0": "自设稿件",
    "1": "毛毛照片",
    "2": "官方设定",
}
MESSAGE_MAX_LEN = 50
MAX_IMAGE_BYTES = 15 * 1024 * 1024

# 插件信息
PLUGIN_NAME = "astrbot_plugin_Furimg_Cloud"  # 与 metadata.yaml 的 name 一致
PLUGIN_AUTHOR = "huilongxiji"
PLUGIN_DESC = "煌秋兽兽图鉴对接插件，用来获取一张精选的 furry 图片，可以是毛毛照片、自设稿件或官方设定，所有图片均来自群友投稿"
PLUGIN_VERSION = "2.0.0"
PLUGIN_REPO = "https://github.com/huilongxiji/astrbot_plugin_Furimg_Cloud"

# 路径常量
# 使用 resolve() 确保获取绝对路径并解析符号链接
PLUGIN_DIR = Path(__file__).resolve().parent

# DATA_DIR 通过 StarTools.get_data_dir 动态获取，由主模块初始化
# 正确的数据目录应该是：data/plugin_data/astrbot_plugin_Furimg_Cloud
DATA_DIR: Path | None = None
