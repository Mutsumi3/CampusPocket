# -*- coding: utf-8 -*-
"""
校园口袋记账 App —— 主程序（Python / Kivy）

这个文件负责「逻辑」：数据保存与读取、日历生成、记账计算、弹窗交互。
界面的「长相」写在同目录的 money.kv 里。两者配合方式：
  - Kivy 在加载 money.kv 时，会按这里定义的类名（如 CalendarCard）去找对应的界面规则；
  - 界面上按钮的 on_press 会回调到这里的方法（如 root.add_income()）；
  - 这里通过 self.ids.xxx 访问界面上带 id 的控件（如 self.ids.calendar_grid）。

整体阅读顺序建议：
  1) 数据持久化（load_store / save_store）
  2) 各种控件类（DayCell / RoundedDayButton / GearButton / AmountPopup ...）
  3) 核心类 CalendarCard（月份切换、日期渲染、记账、清空）
  4) AppRoot 浮层 + CampusPocketApp 启动
"""

import os          # 处理文件路径
import calendar    # 取某月的天数、第一天是星期几
import json        # 读写本地账本 JSON 文件
import re          # 校验算式、切分小数点
from datetime import date   # 取系统当天日期

# ---------- 让 Windows 桌面端能显示中文输入法候选框 ----------
# Kivy 在 Windows 上用 SDL2 渲染窗口，默认不弹出系统输入法的候选词窗口，
# 导致 TextInput 里打不出中文。这个环境变量要在 kivy 加载前设置才生效。
# 设置了它之后，点击输入框就能正常调用微软拼音/搜狗等输入法输入中文。
os.environ.setdefault('SDL_HINT_IME_SHOW_UI', '1')

# Kivy 配置：把窗口默认尺寸固定成手机竖屏比例（400 x 720）
from kivy.config import Config
Config.set('graphics', 'width', '400')
Config.set('graphics', 'height', '720')

# ---------- 中文字体设置（桌面 / 安卓通用）----------
# Kivy 默认的 Roboto 字体不含中文，必须换成一个含中文字形的字体来“顶替”它，
# 否则界面里的中文会变成方块。
# 手机上没有 C:/Windows/Fonts，所以把开源思源黑体放进 assets/fonts/ 一起打包，
# 两个平台都优先用这个内置字体，外观一致，也避免微软字体的版权问题。
from kivy.core.text import LabelBase
import platform

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # 代码所在目录（打包后为 app 内部目录）
_BUNDLED_FONT = os.path.join(_BASE_DIR, 'assets', 'fonts', 'NotoSansSC-Regular.ttf')

if os.path.exists(_BUNDLED_FONT):
    font_path = _BUNDLED_FONT          # 内置思源黑体（打包 / 桌面都用它）
elif platform.system() == 'Windows':
    font_path = 'C:/Windows/Fonts/msyh.ttc'  # 兜底：内置字体缺失时用系统微软雅黑
else:
    font_path = None                   # 实在找不到就用 Kivy 默认字体

if font_path:
    LabelBase.register(name='Roboto', fn_regular=font_path)  # 覆盖默认字体，让中文正常显示

# ---------- 全局窗口背景色 ----------
from kivy.core.window import Window
from kivy.utils import get_color_from_hex
# Window 在无界面测试环境下可能为 None，加判断避免报错
if Window is not None:
    Window.clearcolor = get_color_from_hex('#F0F8FF')  # 浅蓝背景（背景图之下的兜底色）

# 背景图 / 图标资源路径（桌面与安卓都从 assets 目录读取）
_BG_IMAGE = os.path.join(_BASE_DIR, 'assets', 'background.jpg')   # 星空鱼背景图
_ICON_IMAGE = os.path.join(_BASE_DIR, 'assets', 'icon.png')       # 鱼骨图标

# 桌面端窗口图标；安卓端的应用图标由 buildozer.spec 的 icon.filename 负责
if Window is not None and os.path.exists(_ICON_IMAGE):
    try:
        Window.set_icon(_ICON_IMAGE)
    except Exception:
        pass  # 某些平台/无界面环境不支持设置窗口图标，忽略即可

# ---------- Kivy 各类控件 / 工具 ----------
from kivy.app import App
from kivy.lang import Builder
from kivy.metrics import dp              # dp：按屏幕密度缩放的尺寸单位
from kivy.uix.boxlayout import BoxLayout # 线性布局（横向/纵向排列）
from kivy.uix.floatlayout import FloatLayout  # 浮层布局（控件可自由定位、互相叠加）
from kivy.uix.label import Label         # 文字标签
from kivy.uix.widget import Widget       # 基础控件（不自动布局子控件）
from kivy.uix.behaviors import ButtonBehavior  # 让任意控件获得“可点击”能力
from kivy.graphics import Color, Ellipse, Rectangle, PushMatrix, PopMatrix, Rotate  # 画布绘图指令
from kivy.properties import ListProperty, BooleanProperty, StringProperty, NumericProperty  # Kivy 属性类型

# ==================== 支付通知自动记账（仅安卓）====================
# 原理：安卓的 NotificationListenerService 把支付宝/微信的支付通知广播出来，
# Python 在这里接收广播、解析出金额和商户，自动写进当天的账本。
# 桌面端没有这些安卓模块，全部用 try/except 兜住，保证程序照常运行。
try:
    from android.broadcast import BroadcastReceiver as _BroadcastReceiver  # p4a 提供的广播接收器
    from jnius import autoclass as _autoclass, cast as _cast  # pyjnius：调用 Java 类
    _ANDROID = True
except Exception:
    _BroadcastReceiver = None
    _autoclass = None
    _cast = None
    _ANDROID = False

# 通知广播的 action，必须与 Java 服务里的 ACTION 完全一致
_NOTIFY_ACTION = 'com.campus.campuspocket.NOTIFICATION'
# 支付宝 / 微信的通知包名
_PAY_PACKAGES = ('alipay', 'com.tencent.mm')

# 已处理的通知 id 集合：同一条通知系统可能重复推送，用它去重，避免重复记账
_handled_notification_ids = set()


def parse_payment_notification(title, text):
    """从一条支付通知的文字里解析出 (kind, amount, note)。

    kind 为 'expense'（支出）或 'income'（收入）；解析不出金额返回 None。
    通知文案各家平台、各个版本都不一样，这里用关键词做尽力而为的匹配，
    匹配不到金额就干脆不记账（宁可漏记，也不能记错）。
    """
    import re
    content = f'{title or ""} {text or ""}'.strip()
    if not content:
        return None

    # 1) 先用正则找金额：支持 ¥30 / 30.00元 / 支付30.5 等写法
    m = re.search(r'[¥￥]?\s*(\d+(?:\.\d{1,2})?)\s*元?', content)
    if not m:
        return None
    try:
        amount = float(m.group(1))
    except ValueError:
        return None
    if amount <= 0:
        return None

    # 2) 判断收入还是支出
    # 先把平台名/通用词剔除，否则标题里的「微信支付」「支付宝」含“支付/付”
    # 会被误判成支出。只用剩下的正文判断方向。
    import re as _re
    kw_content = _re.sub(r'微信支付|支付宝|微信支付成功|微信', '', content)
    # 收入关键词：收款、收入、到账、退款、转入、红包（收到）
    income_words = ('收入', '收款', '到账', '退款', '转入', '已收', '收钱')
    # 支出关键词：付款、支出、消费、支付、转出、扣款
    expense_words = ('支出', '付款', '消费', '支付', '转出', '扣款', '已付')
    is_income = any(w in kw_content for w in income_words)
    is_expense = any(w in kw_content for w in expense_words)
    # 两边都命中时（如“退款成功”里既有“退款”又可能有“支付”），收入优先
    if is_income:
        kind = 'income'
    elif is_expense:
        kind = 'expense'
    else:
        return None  # 无法确定收支方向，不记账

    # 3) 商户/备注：优先取标题，再取正文，去掉金额和常见前缀词，做个简单清理
    note = (title or text or '').strip()
    note = re.sub(r'[¥￥]?\s*\d+(?:\.\d{1,2})?\s*元?', '', note).strip()
    note = re.sub(r'^(支付宝|微信支付|微信|通知)[,，]?\s*', '', note).strip()
    if not note:
        note = '支付通知'
    return kind, amount, note[:40]  # 备注最多 40 字，避免过长


# ==================== 一、数据持久化 ====================
# 账本存成一个 JSON 文件，就放在本 py 文件同目录，名字叫 pocket_data.json。
# 数据结构长这样：
# {
#   "2026-11": {                       <- 月份 key，格式 YYYY-MM
#       "initial": 1000.0,             <- 本月初始费用
#       "days": {                      <- 每天的收支
#           15: {"income": 150.0, "expense": 30.0},
#           16: {...}
#       }
#   }
# }
def get_data_file():
    """返回账本文件的路径（按平台自动选择可写目录）。

    - 安卓：App 安装目录是只读的，必须写到 App 的私有数据目录
      （user_data_dir，形如 /data/data/包名/files），否则保存会失败。
    - Windows 桌面：仍写在代码目录旁边，保持原来的行为，方便查看数据文件。
    """
    try:
        from kivy.app import App
        app = App.get_running_app()
        if app is not None and getattr(app, 'user_data_dir', None):
            android_dir = app.user_data_dir
            os.makedirs(android_dir, exist_ok=True)
            return os.path.join(android_dir, 'pocket_data.json')
    except Exception:
        pass
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pocket_data.json')


def load_store():
    """读取本地账本文件；文件不存在或损坏时返回空字典 {}。"""
    path = get_data_file()
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            # 【重要】JSON 对象的键只能是字符串：运行时日期键是整数 15，
            # 存进文件会变成 "15"。如果直接读回来，界面再用整数 15 去查找
            # （m['days'].get(day)）就会全部落空——表现为重启后格子下方金额
            # 小字退回灰色 0.00、记录标记消失、查看窗读到 0。
            # 所以这里把每个月的 days 键统一还原成 int。
            for month in data.values():
                days = month.get('days', {})
                if isinstance(days, dict):
                    month['days'] = {
                        int(k): v for k, v in days.items()
                        if str(k).isdigit()   # 只保留纯数字的键，防止脏数据导致转换失败
                    }
            return data
        except Exception:
            pass  # 读取或解析失败就当作没有数据，保证 App 仍能启动
    return {}


def save_store(store):
    """把整个账本写回 JSON 文件（覆盖写）。"""
    try:
        with open(get_data_file(), 'w', encoding='utf-8') as f:
            json.dump(store, f, ensure_ascii=False, indent=2)  # indent=2 让文件便于人眼查看
    except Exception as e:
        print('保存失败:', e)


# ==================== 二、界面控件类 ====================
# 这些类本身几乎不写界面，只定义“有哪些属性 / 能做什么”。
# 它们的外观看 money.kv 里同名的 <类名> 规则决定。

class DayCell(BoxLayout):
    """一个日期格子：上方圆角日期方块 + 下方金额小字（上下排列）。"""
    day_number = NumericProperty(0)          # 日期数字（整数），程序内部用
    day_text = StringProperty('')            # 日期文字（字符串），显示用；空格子这个值为空
    amount_text = StringProperty('0.00')     # 下方小字内容，如 0.00 / +120.00 / -30.00
    amount_color = ListProperty([0.212, 0.259, 0.31, 1])  # 小字颜色，默认灰 #36424F（再加深50%）
    cell_color = ListProperty([0.918, 0.957, 1.0, 1])      # 日期方块底色，浅蓝 #EAF4FF
    is_today = BooleanProperty(False)        # 是不是系统今天（高亮）
    is_selected = BooleanProperty(False)     # 是不是当前选中的日期（加深）
    has_data = BooleanProperty(False)        # 当天有没有记账（决定右上角小圆点）


class RoundedDayButton(ButtonBehavior, Label):
    """圆角正方形日期方块。
    继承 Label：日期数字由它自己渲染（不再往里塞子控件，避免不显示的问题）；
    混入 ButtonBehavior：让它能接收 on_press 点击事件。
    背景的圆角方块在 kv 里用 canvas 画，金额小字则交给外层 DayCell。
    """
    cell_color = ListProperty([0.918, 0.957, 1.0, 1])
    is_today = BooleanProperty(False)
    is_selected = BooleanProperty(False)
    has_data = BooleanProperty(False)


class SoftButton(ButtonBehavior, Label):
    """通用浅色圆角按钮，界面上的 + / − / “知道了” 等都用这个类。"""
    pass


class BalanceBar(ButtonBehavior, BoxLayout):
    """本月余额条：整条都能点击（点击弹初始费用窗），内部横排“标题 + 金额”两个 Label。"""
    pass


class GearButton(ButtonBehavior, Widget):
    """左上角的齿轮设置按钮：没有图片，直接用 canvas 画出来。"""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._teeth = []  # 保存 8 个齿的旋转指令和矩形，方便尺寸变化时重画
        with self.canvas.before:
            Color(rgba=get_color_from_hex('#6E9BC9'))
            self._body = Ellipse()
            for i in range(8):
                PushMatrix()
                rot = Rotate(angle=i * 45)
                rect = Rectangle()
                PopMatrix()
                self._teeth.append((rot, rect))
            Color(rgba=get_color_from_hex('#FFFFFF'))
            self._hole = Ellipse()
        # 位置或尺寸变化时重新计算各图形的位置
        self.bind(pos=self._redraw, size=self._redraw)
        self._redraw()

    def _redraw(self, *args):

        cx, cy = self.center
        r = min(self.width, self.height) / 2.0   # 以较短边的一半作为基准半径
        # 齿轮主体圆
        body_d = r * 1.35
        self._body.pos = (cx - body_d / 2, cy - body_d / 2)
        self._body.size = (body_d, body_d)
        # 8 个齿：把小矩形放到圆周上，并各自绕中心旋转
        tw, th = r * 0.34, r * 0.42
        for rot, rect in self._teeth:
            rot.origin = (cx, cy)                 # 旋转中心设为齿轮中心
            rect.pos = (cx - tw / 2, cy + r * 0.62)
            rect.size = (tw, th)
        # 中心孔
        hole_d = r * 0.52
        self._hole.pos = (cx - hole_d / 2, cy - hole_d / 2)
        self._hole.size = (hole_d, hole_d)


class InfoPopup(BoxLayout):
    """点击日期两次后弹出的“今日收入 / 今日消费”查看窗内容（仅查看，不可编辑）。"""
    pass


class DetailRow(BoxLayout):
    """详情弹窗里的一行明细：左边备注，右边金额。"""
    note_text = StringProperty('')
    amount_text = StringProperty('')
    amount_color = ListProperty([0.235, 0.702, 0.443, 1])  # 默认浅绿（收入）


class AmountPopup(BoxLayout):
    """数字键盘弹窗的内容逻辑：按键显示什么就输入什么，运算符互相替换而不是叠加。"""
    OPERATORS = ('+', '−', '×', '÷')  # 四个运算符（用数学符号显示，求值前会转成 Python 符号）

    def _display(self):
        """找到显示屏 Label。
        kv 里 ids 挂在弹窗外层（ModalView）上，而不是这个 AmountPopup 上，
        所以要从自己开始沿 parent 链向上找含 calc_display 的节点。
        """
        node = self
        while node is not None:
            if 'calc_display' in getattr(node, 'ids', {}):
                return node.ids.calc_display
            node = node.parent
        return None

    def _note_input(self):
        """找到备注输入框（同样沿 parent 链向上找，因为 id 挂在外层 ModalView）。"""
        node = self
        while node is not None:
            if 'note_input' in getattr(node, 'ids', {}):
                return node.ids.note_input
            node = node.parent
        return None

    def insert_note(self, word):
        """把常用备注词插入输入框：已有内容就追加，没有就直接填入。"""
        box = self._note_input()
        if box is None:
            return
        if box.text.strip():
            box.text = box.text.rstrip() + ' ' + word
        else:
            box.text = word

    def clear_note(self):
        """清空备注输入框（给快捷词区的“清除”按钮用）。"""
        box = self._note_input()
        if box is not None:
            box.text = ''

    def press_key(self, key):
        """处理一次按键：key 就是按钮上显示的字符。"""
        disp = self._display()
        if disp is None:
            return
        text = disp.text
        if key == 'C':                 # 清空全部
            disp.text = ''
        elif key == '⌫':               # 退格，删掉最后一个字符
            disp.text = text[:-1]
        elif key in self.OPERATORS:    # 运算符交给 _press_operator 处理替换逻辑
            self._press_operator(key)
        elif key == '.':               # 小数点：同一段数字里只允许一个点
            seg = re.split(r'[+\−×÷()]', text)[-1]  # 取最后一个运算符之后的那段数字
            if '.' not in seg:
                disp.text = text + '.'
        elif key == '=':               # 等号：立即算出结果并显示在屏幕上
            value = CalendarCard.eval_expression(text.strip())
            if value is not None:
                disp.text = f'{value:g}'  # :g 去掉多余的小数零，如 600.0 -> 600
        else:                          # 数字 0-9 或括号，直接追加
            disp.text = text + key

    def _press_operator(self, op):
        """输入运算符：如果屏幕末尾已经是运算符，就用新的替换掉它，避免 ++、+× 这种叠加。"""
        disp = self._display()
        if disp is None:
            return
        text = disp.text
        if not text:
            # 空屏幕时只允许用 − 作为负号开头
            if op == '−':
                disp.text = '−'
            return
        if text[-1] in self.OPERATORS:
            disp.text = text[:-1] + op   # 末尾是运算符 -> 替换
        else:
            disp.text = text + op        # 末尾是数字/右括号 -> 追加


class InitialPopup(BoxLayout):
    """编辑初始费用弹窗内容（现在也复用数字键盘，此类仅保留兼容）。"""
    pass


# ==================== 三、核心类：CalendarCard ====================
# 整个日历卡片。界面结构在 kv 里，这里实现全部业务逻辑。
class CalendarCard(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.store = load_store()          # 启动时读取账本（含日期键还原）
        today = date.today()
        self.current_year = today.year     # 当前显示的年
        self.current_month = today.month   # 当前显示的月
        self.selected_day = None           # 当前选中的日期（None 表示没选）

        # 四个弹窗都延迟创建：第一次用到时才 new，避免启动时就加载
        self._info_popup = None     # 日期查看窗
        self._amount_popup = None   # 记账键盘窗
        self._initial_popup = None  # 初始费用键盘窗
        self._settings_popup = None # 设置窗
        self._detail_popup = None   # 收支明细窗（备注+金额）
        self._viewing_day = None    # 当前查看窗对应的日期，供明细窗使用

        self.update_calendar()   # 生成日历格子
        self.refresh_balance()   # 刷新余额和格子上的金额小字

    # ---------- 月份切换 ----------
    def prev_month(self):
        """上一月：跨年时年份减一、月份回到 12。"""
        if self.current_month == 1:
            self.current_month = 12
            self.current_year -= 1
        else:
            self.current_month -= 1
        self.on_month_changed()

    def next_month(self):
        """下一月：跨年时年份加一、月份回到 1。"""
        if self.current_month == 12:
            self.current_month = 1
            self.current_year += 1
        else:
            self.current_month += 1
        self.on_month_changed()

    def on_month_changed(self):
        """月份变化后：取消选中、重建日历、重算余额。"""
        self.selected_day = None
        self.update_calendar()
        self.refresh_balance()

    # ---------- 账本数据访问 ----------
    def month_key(self):
        """把当前年月转成账本 key，如 2026 年 11 月 -> '2026-11'。"""
        return f'{self.current_year:04d}-{self.current_month:02d}'

    def get_month(self):
        """取出当前月的数据字典；没有就新建（initial=0，days={}）。"""
        key = self.month_key()
        return self.store.setdefault(key, {'initial': 0.0, 'days': {}})

    def get_day(self, day):
        """取出某天的收支；没记过账就返回 0/0。"""
        return self.get_month()['days'].get(day, {'income': 0.0, 'expense': 0.0})

    def save(self):
        """把内存里的账本写回本地文件。"""
        save_store(self.store)

    def month_totals(self):
        """统计本月：(初始费用, 总收入, 总支出, 余额)。
        余额公式 = 初始费用 + 本月所有收入 − 本月所有支出。
        """
        m = self.get_month()
        income = sum(d.get('income', 0.0) for d in m['days'].values())
        expense = sum(d.get('expense', 0.0) for d in m['days'].values())
        initial = m.get('initial', 0.0)
        balance = initial + income - expense
        return initial, income, expense, balance

    def refresh_balance(self):
        """刷新界面：底部余额文字 + 每个格子的金额小字和记录标记。"""
        initial, income, expense, balance = self.month_totals()
        self.ids.balance_label.text = f'¥ {balance:,.2f}'  # 千分位 + 两位小数
        self.update_day_marks()

    # ---------- 日历渲染 ----------
    def update_calendar(self):
        """重建整个日历网格：前面补空格、中间填日期、后面补空格，凑满 42 格（6 行 x 7 列）。"""
        self.ids.month_label.text = f'{self.current_year} 年 {self.current_month} 月'

        grid = self.ids.calendar_grid
        grid.clear_widgets()  # 清空旧格子，避免重复叠加

        # monthrange 返回 (第一天是星期几 0=周一, 本月天数)
        first_weekday, days_in_month = calendar.monthrange(
            self.current_year, self.current_month
        )
        today = date.today()

        # 月首之前的空格子（opacity=0 让它们不可见但仍占位，保持 7 列对齐）
        for _ in range(first_weekday):
            grid.add_widget(DayCell(opacity=0))

        m = self.get_month()
        # 逐个生成有日期的格子
        for day in range(1, days_in_month + 1):
            rec = m['days'].get(day)                       # 当天记录，没记过是 None
            amount_text, amount_color = self._day_amount_view(rec)
            cell = DayCell(
                day_number=day,
                day_text=str(day),
                amount_text=amount_text,
                amount_color=amount_color,
                has_data=day in m['days'],                 # 有记录就显示小圆点
                is_selected=(day == self.selected_day),    # 是否是选中日期
            )
            # 如果是系统今天，标记为今日（今天和选中都用不同底色高亮）
            if (self.current_year, self.current_month, day) == (
                today.year, today.month, today.day
            ):
                cell.is_today = True
            # 点击绑定到格子内部的日期按钮上（DayCell 本身不接收点击）
            # d=day 用默认参数“锁住”当前日期，避免循环变量到最后都指向同一天
            cell.ids.day_btn.bind(on_press=lambda inst, d=day: self.on_day_click(d))
            grid.add_widget(cell)

        # 月末之后补空格，凑够固定 42 格，保证日历高度稳定不跳动
        total_cells = 42
        used_cells = first_weekday + days_in_month
        for _ in range(total_cells - used_cells):
            grid.add_widget(DayCell(opacity=0))

    def _day_amount_view(self, rec):
        """根据某天记录算出格子下方小字的 (文本, 颜色)。
        净额 = 收入 − 支出：
          正数 -> 浅绿色 +数字；负数 -> 红色带负号；没记录或为 0 -> 灰色 0.00。
        """
        gray = get_color_from_hex('#36424F')  # 灰色再加深50%（原 #6B849E）
        if not rec:
            return '0.00', gray
        income = rec.get('income', 0.0)
        expense = rec.get('expense', 0.0)
        net = income - expense
        if net > 0:
            return f'+{net:,.2f}', get_color_from_hex('#17462C')  # 绿色再加深50%（原 #2E8B57 → #17462C）
        if net < 0:
            return f'{net:,.2f}', get_color_from_hex('#C0392B')  # 负数红色，自带负号
        return '0.00', gray

    def update_day_marks(self):
        """遍历网格里的格子，按最新数据刷新小字、颜色和小圆点（记账/清空后调用）。"""
        m = self.get_month()
        for cell in self.ids.calendar_grid.children:
            if isinstance(cell, DayCell) and cell.day_text:  # 跳过空格子
                try:
                    day = int(cell.day_text)
                except ValueError:
                    continue
                cell.has_data = day in m['days']
                cell.amount_text, cell.amount_color = self._day_amount_view(
                    m['days'].get(day)
                )

    def _set_selected(self, day):
        """把某天设为选中：更新 selected_day，并让该格子加深、其它格子取消加深。"""
        self.selected_day = day
        for cell in self.ids.calendar_grid.children:
            if isinstance(cell, DayCell) and cell.day_text:
                try:
                    cell.is_selected = (int(cell.day_text) == day)
                except ValueError:
                    pass

    # ---------- 点击日期：第一次选中，第二次查看 ----------
    def on_day_click(self, day):
        """点同一天两次才弹详情：第一次只加深选中，第二次才弹查看窗。
        点到别的日期会重新算“第一次”，不会误弹。
        """
        if self.selected_day == day:
            rec = self.get_day(day)
            title = f'{self.current_year} 年 {self.current_month} 月 {day} 日'
            self._viewing_day = day  # 记住当前查看的是哪天，供明细窗读取
            self._show_info(title, rec['income'], rec['expense'])
        else:
            self._set_selected(day)

    def _show_info(self, title, income, expense):
        """打开“查看当日收支”弹窗，填入标题和金额。"""
        from kivy.factory import Factory
        if self._info_popup is None:
            self._info_popup = Factory.InfoModalView()  # Factory 按 kv 里的类名创建实例
        view = self._info_popup
        view.ids.info_title.text = title
        view.ids.info_income.text = f'¥ {income:,.2f}'
        view.ids.info_expense.text = f'¥ {expense:,.2f}'
        view.open()

    def show_detail(self, kind):
        """打开明细窗：列出当天该类（收入/消费）每一笔的备注与金额。"""
        from kivy.factory import Factory
        day = self._viewing_day
        if day is None:
            return
        rec = self.get_day(day)
        is_income = (kind == 'income')
        notes_key = 'income_notes' if is_income else 'expense_notes'
        color = get_color_from_hex('#3CB371') if is_income else get_color_from_hex('#C0392B')
        name = '收入' if is_income else '消费'

        if self._detail_popup is None:
            self._detail_popup = Factory.DetailModalView()
        view = self._detail_popup
        view.ids.detail_title.text = (
            f'{self.current_year} 年 {self.current_month} 月 {day} 日 · {name}明细'
        )

        box = view.ids.detail_list
        box.clear_widgets()
        notes = rec.get(notes_key, [])
        if notes:
            for item in notes:
                box.add_widget(DetailRow(
                    note_text=item.get('note') or '（未填写备注）',
                    amount_text=f"¥ {item.get('amount', 0.0):,.2f}",
                    amount_color=color,
                ))
        else:
            # 兼容旧数据：没有明细列表时，只显示一条汇总行
            box.add_widget(DetailRow(
                note_text='（该笔记录无明细，仅显示汇总）',
                amount_text=f"¥ {rec.get(kind, 0.0):,.2f}",
                amount_color=color,
            ))
        view.ids.detail_total.text = f'合计：¥ {rec.get(kind, 0.0):,.2f}'
        view.open()

    # ---------- + / − / 本月余额：统一数字键盘 ----------
    def add_income(self):
        """点 + 号：打开键盘，准备记一笔收入。"""
        self._open_amount('收入', 'income')

    def add_expense(self):
        """点 − 号：打开键盘，准备记一笔支出。"""
        self._open_amount('消费', 'expense')

    def _open_amount(self, label, kind):
        """打开记账键盘弹窗。kind 为 'income' 或 'expense'，确定时据此写入对应字段。"""
        from kivy.factory import Factory
        if self._amount_popup is None:
            self._amount_popup = Factory.AmountModalView()
        view = self._amount_popup
        view.kind = kind
        view.ids.amount_title.text = f'记一笔{label}'
        view.ids.calc_display.text = ''  # 每次打开都清空屏幕
        # 提示行显示当前选中的日期，没选就提示先选日期
        view.ids.calc_hint.text = (
            f'{self.current_year}-{self.current_month:02d}-'
            f'{self.selected_day:02d}' if self.selected_day else '请先选择一个日期'
        )
        view.ids.calc_hint.color = get_color_from_hex('#93AAC4')
        # 清空上次的备注（记账弹窗才有 note_input）
        if 'note_input' in view.ids:
            view.ids.note_input.text = ''
        view.open()

    def open_initial(self):
        """点本月余额：打开键盘编辑本月初始费用，屏幕预填当前初始值。"""
        from kivy.factory import Factory
        if self._initial_popup is None:
            self._initial_popup = Factory.InitialModalView()
        view = self._initial_popup
        view.kind = 'initial'
        view.ids.amount_title.text = '编辑本月初始费用'
        initial = self.get_month().get('initial', 0.0)
        view.ids.calc_display.text = f'{initial:g}' if initial else ''
        view.ids.calc_hint.text = f'{self.current_year} 年 {self.current_month} 月 的起始金额'
        view.ids.calc_hint.color = get_color_from_hex('#93AAC4')
        view.open()

    @staticmethod
    def eval_expression(expr):
        """安全求解四则运算表达式，返回 float；不合法返回 None。
        用白名单正则限制只能出现数字和运算符，再用空 builtins 的 eval，避免执行危险代码。
        """
        if not expr:
            return None
        # 键盘上显示的是 × ÷ −，先替换成 Python 能算的 * / -
        expr = expr.replace('×', '*').replace('÷', '/').replace('−', '-')
        # 白名单：只允许数字、小数点、四则运算符、括号、空白
        if not re.fullmatch(r'[0-9\.\+\-\*\/\(\)\s]+', expr):
            return None
        try:
            value = eval(expr, {'__builtins__': {}}, {})  # 禁掉内置函数，防止注入
        except Exception:
            return None  # 除数为 0、括号不匹配等都算无效
        if isinstance(value, (int, float)):
            return float(value)
        return None

    def confirm_amount(self, view):
        """键盘【确定】：求值时按 view.kind 决定写到初始费用还是某天收支，然后保存并刷新界面。"""
        value = self.eval_expression(view.ids.calc_display.text.strip())
        if value is None:
            view.ids.calc_hint.text = '请输入有效的算式（支持 + − × ÷）'
            view.ids.calc_hint.color = get_color_from_hex('#C0392B')
            return

        kind = view.kind
        if kind == 'initial':
            # 编辑初始费用：直接覆盖本月 initial
            self.get_month()['initial'] = value
        else:
            # 记一笔：必须先选中日期
            if self.selected_day is None:
                view.ids.calc_hint.text = '请先点击一个日期'
                view.ids.calc_hint.color = get_color_from_hex('#C0392B')
                return
            day = self.selected_day
            rec = self.get_month()['days'].setdefault(
                day, {'income': 0.0, 'expense': 0.0}
            )
            # abs(value)：金额取绝对值，输入负数也不会变成“反向账”
            amount = abs(value)
            rec[kind] = rec.get(kind, 0.0) + amount
            # 把这一笔记成明细：金额 + 备注（供“··”点开的详情窗展示）
            notes_key = 'income_notes' if kind == 'income' else 'expense_notes'
            note = view.ids.note_input.text.strip() if 'note_input' in view.ids else ''
            rec.setdefault(notes_key, []).append({'amount': amount, 'note': note})
        self.save()
        self.refresh_balance()  # 立即更新余额和格子小字
        view.dismiss()           # 关闭弹窗

    def auto_record_payment(self, kind, amount, note):
        """由支付通知自动记一笔账：写到今天，和手动记账完全同一套数据结构。"""
        today = date.today()
        # 自动记账归到当前显示的月份（用户正在看哪个月就记到哪个月）
        rec = self.get_month()['days'].setdefault(
            today.day, {'income': 0.0, 'expense': 0.0}
        )
        rec[kind] = rec.get(kind, 0.0) + amount
        notes_key = 'income_notes' if kind == 'income' else 'expense_notes'
        rec.setdefault(notes_key, []).append({'amount': amount, 'note': note})
        self.save()
        self.refresh_balance()  # 余额和格子小字立即更新
        return f'已自动记账：{note} ¥{amount:.2f}'

    # ---------- 左上角齿轮：设置弹窗 ----------
    def open_settings(self):
        """打开设置弹窗（清空本月 / 清空今日）。"""
        from kivy.factory import Factory
        if self._settings_popup is None:
            self._settings_popup = Factory.SettingsModalView()
        view = self._settings_popup
        view.ids.settings_hint.text = ''
        view.ids.settings_hint.color = get_color_from_hex('#93AAC4')
        view.open()

    def clear_current_month(self):
        """清空当前显示月份的所有日期记录，但保留初始费用。"""
        m = self.get_month()
        m['days'] = {}
        self.save()
        self.selected_day = None
        self.update_calendar()
        self.refresh_balance()
        view = self._settings_popup
        if view:
            view.ids.settings_hint.text = '已清空本月所有记录'
            view.ids.settings_hint.color = get_color_from_hex('#5B8FC7')

    def clear_today(self):
        """只清空“系统当天”那一笔，其它日期不动。"""
        today = date.today()
        key = f'{today.year:04d}-{today.month:02d}'
        store = self.store.get(key)
        if store and today.day in store.get('days', {}):
            del store['days'][today.day]
            self.save()
        # 如果当前显示的正好是今天所在月份，刷新界面；否则只改数据不刷新
        if self.current_year == today.year and self.current_month == today.month:
            self.selected_day = None
            self.update_calendar()
            self.refresh_balance()
        view = self._settings_popup
        if view:
            view.ids.settings_hint.text = f'已清空今日（{today.month}月{today.day}日）记录'
            view.ids.settings_hint.color = get_color_from_hex('#5B8FC7')


# 手动加载 kv 文件：因为 kv 文件名 money.kv 与 App 类名 CampusPocketApp 不对应，
# Kivy 不会自动找到它，所以要在这里显式加载。
Builder.load_file(os.path.join(os.path.dirname(__file__), 'money.kv'))


class AppRoot(FloatLayout):
    """窗口最外层浮层：中间放日历卡片，左上角单独放齿轮按钮。
    用浮层是因为齿轮要浮在窗口角落，不参与卡片内部的布局流，不会挤压翻页箭头。
    """
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # ---- 背景图：完全不透明、醒目铺满整个界面 ----
        # canvas.before 的内容先于子控件绘制，日历和齿轮浮在背景图之上。
        # alpha=1 让背景图 100% 显示；卡片白底已在 money.kv 设为透明，
        # 所以背景图会从卡片内外完整透出，占满整个窗口。
        with self.canvas.before:
            Color(1, 1, 1, 1)  # alpha=1，背景图完全不透明
            self.bg_rect = Rectangle(
                source=_BG_IMAGE if os.path.exists(_BG_IMAGE) else '',
                pos=self.pos, size=self.size)
        # 窗口尺寸/位置变化时让背景图始终铺满整个窗口
        self.bind(pos=self._update_bg, size=self._update_bg)

        self.card = CalendarCard()
        self.add_widget(self.card)
        # 齿轮缩小到 22dp，钉在窗口左上角，与翻页箭头完全分离
        self.gear = GearButton(size_hint=(None, None), size=(dp(22), dp(22)))
        self.gear.bind(on_press=self._on_gear)
        # 不用 pos_hint：浮层里它可能不生效导致齿轮掉到左下角，
        # 改用绝对坐标，并绑定 size 变化让齿轮始终贴着左上角。
        self.bind(size=self._place_gear)
        self._place_gear()
        self.add_widget(self.gear)

    def _place_gear(self, *args):
        """把齿轮放到左上角。Kivy 坐标原点在左下角，所以 y 用 高度−偏移量。"""
        self.gear.pos = (dp(11), self.height - dp(36))

    def _update_bg(self, *args):
        """窗口大小/位置变化时，让背景图始终铺满整个窗口。"""
        self.bg_rect.pos = self.pos
        self.bg_rect.size = self.size

    def _on_gear(self, *_):
        self.card.open_settings()

    # 弹窗的 kv 里写的是 app.root.xxx()，而 app.root 是 AppRoot，
    # 真正的业务方法在 self.card 上，所以这里做一层转发。
    def confirm_amount(self, view):
        return self.card.confirm_amount(view)

    def confirm_initial(self, view):
        return self.card.confirm_amount(view)

    def clear_current_month(self):
        return self.card.clear_current_month()

    def clear_today(self):
        return self.card.clear_today()

    def show_detail(self, kind):
        return self.card.show_detail(kind)

    def open_notification_settings(self):
        """转发到 App：跳转系统通知授权页。"""
        from kivy.app import App
        app = App.get_running_app()
        if app is not None:
            app.open_notification_settings()


class CampusPocketApp(App):
    """App 入口：build() 返回根控件，Kivy 负责把它显示到窗口里。"""
    def build(self):
        root = AppRoot()
        # 现在 App 实例与 user_data_dir 都已就绪，重新读一次账本，
        # 确保安卓上加载的是私有数据目录里的文件（而不是只读的安装目录）。
        root.card.store = load_store()
        root.card.refresh_balance()
        self.root_widget = root
        # 安卓：启动通知广播接收器，准备接收支付宝/微信的支付通知
        self._setup_notification_listener()
        return root

    # ---------- 支付通知自动记账（仅安卓）----------
    def _setup_notification_listener(self):
        """注册广播接收器，接收 Java 服务发来的支付通知。桌面端直接跳过。"""
        if not _ANDROID or _BroadcastReceiver is None:
            return
        try:
            self.notify_receiver = _BroadcastReceiver(
                self._on_payment_notification, actions=[_NOTIFY_ACTION])
            self.notify_receiver.start()
        except Exception as e:
            print('注册通知接收器失败:', e)

    def _on_payment_notification(self, context, intent):
        """收到一条通知广播：判包名 → 去重 → 解析 → 自动记账。"""
        try:
            Bundle = _autoclass('android.os.Bundle')
            extras = _cast(Bundle, intent.getExtras())
            pkg = str(extras.getString('pkg') or '')
            title = str(extras.getString('title') or '')
            text = str(extras.getString('text') or '')
            nid = extras.getInt('nid', -1)

            # 只处理支付宝/微信的通知，其它通知一律忽略
            if not any(p in pkg.lower() for p in _PAY_PACKAGES):
                return
            # 同一条通知去重，防止系统重复推送导致重复记账
            if nid in _handled_notification_ids:
                return

            result = parse_payment_notification(title, text)
            if not result:
                return  # 解析不出金额/收支方向，宁可不记
            kind, amount, note = result
            _handled_notification_ids.add(nid)

            # 记账与刷新必须在 UI 线程执行（广播回调在后台线程）
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: self._auto_record_on_ui(kind, amount, note), 0)
        except Exception as e:
            print('处理支付通知失败:', e)

    def _auto_record_on_ui(self, kind, amount, note):
        """在 UI 线程里真正写账并给出提示。"""
        try:
            msg = self.root_widget.card.auto_record_payment(kind, amount, note)
            print(msg)
            self._toast(msg)
        except Exception as e:
            print('自动记账失败:', e)

    def _toast(self, message):
        """安卓 Toast 轻提示（失败也不影响主流程）。"""
        try:
            Toast = _autoclass('android.widget.Toast')
            activity = _autoclass('org.kivy.android.PythonActivity').mActivity
            # 本方法只在 UI 线程被调用（见 _auto_record_on_ui），可直接弹 Toast
            Toast.makeText(activity, message, Toast.LENGTH_SHORT).show()
        except Exception:
            pass

    def is_notification_enabled(self):
        """检测用户是否已给本 App 打开「通知使用权」。"""
        if not _ANDROID:
            return False
        try:
            Settings = _autoclass('android.provider.Settings')
            activity = _autoclass('org.kivy.android.PythonActivity').mActivity
            resolver = activity.getContentResolver()
            pkg = activity.getPackageName()
            # ENABLED_NOTIFICATION_LISTENERS 本身是 Java 静态 String，直接传即可
            enabled = Settings.Secure.getString(
                resolver, Settings.Secure.ENABLED_NOTIFICATION_LISTENERS)
            if not enabled:
                return False
            return pkg in str(enabled)
        except Exception:
            return False

    def open_notification_settings(self):
        """跳转到系统的「通知使用权」设置页，让用户手动授权。"""
        if not _ANDROID:
            return
        try:
            Intent = _autoclass('android.content.Intent')
            Settings = _autoclass('android.provider.Settings')
            activity = _autoclass('org.kivy.android.PythonActivity').mActivity
            # ACTION_NOTIFICATION_LISTENER_SETTINGS 是 Java 静态 String 常量
            intent = Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
            activity.startActivity(intent)
        except Exception as e:
            print('打开通知设置失败:', e)


if __name__ == '__main__':
    CampusPocketApp().run()
