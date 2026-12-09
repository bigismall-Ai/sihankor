"""slugify 的单元测试（三个用例）。"""

from toolkit.slugify import slugify


def test_chinese_title_becomes_pinyin_slug():
    """纯中文标题转成小写拼音连字符 slug。"""
    assert slugify("中文标题") == "zhong-wen-biao-ti"


def test_mixed_chinese_and_ascii_keeps_latin_words():
    """中英混排：英文保留并小写，数字保留，中文转拼音，标点折叠成连字符。"""
    assert slugify("Python 3.12 发布了！") == "python-3-12-fa-bu-le"


def test_punctuation_is_folded_and_blank_input_returns_empty():
    """多余标点被折叠/去掉，首尾连字符不保留；空白输入返回空串。"""
    assert slugify("Hello, World! -- 中文") == "hello-world-zhong-wen"
    assert slugify("   ") == ""
