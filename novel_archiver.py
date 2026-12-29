#!/usr/bin/env python3
"""Download a chapter-indexed web novel into TXT and EPUB.

This script intentionally uses only the Python standard library.  Use it only
for pages you may download and keep a polite delay between requests.
"""
from __future__ import annotations

import argparse
from collections import Counter
from difflib import SequenceMatcher
import hashlib
import html
import json
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from http.client import HTTPException
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

USER_AGENT = "NovelArchiver/1.0 (+personal offline archiving; respects delays)"
COOL18_SEARCH_MAX_PAGES = 10
CHAPTER_RE = re.compile(
    r"(?:第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*[章节回话篇卷集]|"
    r"(?:chapter|chap\.?|part)\s*\d+)",
    re.IGNORECASE,
)
SPECIAL_CHAPTER_TOKEN = (
    r"(?:番外(?:篇)?|彩蛋(?:篇)?|楔子|序章|序言|前言|引言|开篇|终章|尾声|后记|"
    r"完本感言|感言|感想|作者的话|创作谈|写在最后|结语|跋|附录)"
)
SPECIAL_CHAPTER_RE = re.compile(SPECIAL_CHAPTER_TOKEN)
IF_ROUTE_RE = re.compile(r"IF\s*(?:线|线路|路线)", re.IGNORECASE)
IF_ROUTE_TOKEN_RE = re.compile(
    r"^IF\s*(?:线|线路|路线)\s*"
    r"(?:[（(【\[]?\s*(?P<phase>上|中|下)\s*[）)】\]]?|"
    r"(?P<number>[0-9]+))?\s*$",
    re.IGNORECASE,
)
IF_ROUTE_BODY_HEADING_RE = re.compile(
    r"^IF\s*[：:]\s*.*?IF\s*(?:线|线路|路线)\s*"
    r"[（(【\[]?\s*(?P<phase>上|中|下)\s*[）)】\]]?\s*"
    r"(?P<body>.*)$",
    re.IGNORECASE,
)
PREFATORY_CHAPTER_RE = re.compile(
    r"^(?:楔子|序章|序言|前言|引言|开篇|序)(?:\s|[：:—-]|$)"
)
ENDING_CHAPTER_RE = re.compile(r"^(?:终章|尾声)(?:\s|[：:—-]|$)")
POSTSCRIPT_CHAPTER_RE = re.compile(
    r"^(?:后记|完本感言|感言|感想|作者的话|创作谈|写在最后|结语|跋)"
    r"(?:\s|[：:—-]|$)"
)
CONTINUATION_PART_RE = re.compile(r"^(?:续写|续篇|续作)$")
REPLY_CHAPTER_RE = re.compile(
    r"(?:第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*[部卷章节回话篇集]|"
    r"番外(?:篇)?|彩蛋(?:篇)?|楔子|序章|终章|尾声|后记|续篇)"
)
CHAPTER_RANGE_RE = re.compile(
    r"[（\(\[]\s*([0-9０-９]{1,4})\s*"
    r"(?:[-－—~～至到]\s*[0-9０-９]{1,4})\s*"
    r"(?:完结|完|全)?\s*[）\)\]]"
)
CHAPTER_SINGLE_RE = re.compile(
    r"【[^】]{1,100}】\s*[（(\[]\s*([0-9０-９]{1,4})\s*[）)\]]\s*$"
)
PAREN_NUMERIC_HEADING_RE = re.compile(
    r"^(?P<decoration>[＊*·•\s　]*)[（(]\s*"
    r"(?P<start>[0-9０-９]{1,4})"
    r"(?:\s*[-－—~～至到]\s*(?P<end>[0-9０-９]{1,4}))?"
    r"\s*[）)]\s*(?P<body>.*)$"
)
PUNCTUATED_NUMERIC_HEADING_RE = re.compile(
    r"^(?P<number>[0-9０-９]{1,4})\s*[.．、·:：]\s*"
    r"(?P<title>\S.{0,120})$"
)
BARE_NUMERIC_MARKER_RE = re.compile(
    r"^(?P<number>[0-9０-９]{1,4})\s*[.．、·:：，,]\s*$"
)
PLAIN_NUMERIC_MARKER_RE = re.compile(
    r"^(?P<number>[0-9０-９]{1,4})$"
)
SERIES_PAREN_NUMERIC_HEADING_RE = re.compile(
    r"^(?![「“\"])(?P<series>[^（(\n]{2,100})[（(]\s*"
    r"(?P<number>[0-9０-９]{1,4})\s*[）)]\s*"
    r"(?P<title>[^，。！？!?；;：「“”]{1,40})$"
)
PAREN_SPECIAL_SERIES_NUMBER_HEADING_RE = re.compile(
    r"^[（(]\s*(?P<kind>番外(?:篇)?|彩蛋(?:篇)?|IF\s*(?:线|线路|路线))\s*[）)]\s*"
    r"(?P<label>\S.{0,60}?)[（(]\s*"
    r"(?P<number>[0-9０-９一二三四五六七八九十百千两〇零]+)\s*[）)]$",
    re.IGNORECASE,
)
PART_ONLY_RE = re.compile(
    r"^第\s*(?P<number>[0-9０-９一二三四五六七八九十百千两〇零]+)\s*部"
    r"(?:\s*[（(]\s*[上中下前后续]\s*[）)])?\s*$"
)
PART_INLINE_CHAPTER_RE = re.compile(
    r"^(?P<part>第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*部)"
    r"(?:\s*[（(]\s*[上中下前后续]\s*[）)])?"
    r"\s*(?P<number>[0-9０-９]{1,4})\s*(?P<body>\S.*)?$"
)
CHAPTER_HEADING_RE = re.compile(
    r"^第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*[章节回话篇卷集](?:\s*.*)?$"
)
CHAPTER_HEADING_IN_LINE_RE = re.compile(
    r"(?P<title>第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*[章节回话篇卷集](?:\s*.*)?)$"
)
BRANCH_PREFIXED_CHAPTER_HEADING_RE = re.compile(
    r"^(?P<branch>[^第\n]{1,30}?(?:版|线))\s*"
    r"(?P<title>第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*"
    r"[章节回话篇卷集](?:\s*.*)?)$",
    re.IGNORECASE,
)
UPLOAD_PREFIXED_CHAPTER_HEADING_RE = re.compile(
    r"^[0-9０-９]{1,4}\s*"
    r"(?P<title>第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*"
    r"[章节回话篇卷集](?:\s*.*)?)$"
)
PROSE_CHAPTER_REFERENCE_RE = re.compile(
    r"^第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*[章节回话篇卷集]"
    r"\s*(?:(?:就|则)?是).{1,100}[。！？!?]$"
)
ZERO_PADDED_HEADING_RE = re.compile(
    r"^(?P<number>[0０][0-9０-９]{2,5})\s*(?P<title>[^0-9０-９\s]\S*)$"
)
MARKDOWN_HEADING_RE = re.compile(
    r"^(?P<marks>#{1,6})\s*(?P<title>.*?)\s*#*\s*$"
)
STORY_HEADING_RE = re.compile(
    r"^第\s*(?P<number>[0-9０-９一二三四五六七八九十百千两〇零]+)\s*篇"
    r"\s*(?P<title>\S.*)?$"
)
NAMED_SECTION_HEADING_RE = re.compile(
    r"^(?P<phase>上部|中部|下部|上篇|中篇|下篇|尾声)"
    r"(?:\s*[：:]\s*(?P<title>\S.*))?$"
)
SPECIAL_HEADING_IN_LINE_RE = re.compile(
    rf"(?P<title>{SPECIAL_CHAPTER_TOKEN}"
    r"(?:[0-9０-９一二三四五六七八九十百千两〇零]{1,4})?"
    r"(?:[（(][^）)\n]{1,80}[）)])?"
    r"(?:[：:\s　·—-].*)?)\s*$"
)
BAD_LINK_TEXT = re.compile(r"(?:上一[章页]|下一[章页]|目录|首页|登录|注册|回复|评论|返回)", re.I)
TERMINAL_NOISE_RE = re.compile(
    r"(?:"
    r"请标记您是否认为本帖内容由AI生成|"
    r"喜欢.+?朋友的这个帖子的话|"
    r"\[\s*用户前期主贴\s*\]|"
    r"内容由网友自行发布分享[，,]?\s*如果违规或侵权|"
    r"User-generated content only\.|"
    r"若发现本帖涉嫌未成年|"
    r"所有跟帖[：:]|"
    r"楼主本月热帖推荐[：:]?|"
    r">>>查看更多帖主社区动态|"
    r"\[\s*广告服务\s*\]"
    r")",
    re.IGNORECASE,
)
DROP_LINE_RE = re.compile(
    r"(?:"
    r"[.．·•]+|"
    r"[¨_=—\-~～·•]{5,}|"
    r"[＊*]{8,}|"
    r"评分完成[：:].{1,200}|"
    r"原创[：:].{0,160}?\d{4}[-_/]\d{1,2}[-_/]\d{1,2}.{0,160}?首发[：:].{1,160}|"
    r"送交者\s*[:：].{1,200}|"
    r"已读\s*\d+\s*次(?:\s+\d+\s*赞)?.*|"
    r"(?:大字阅读|正常字体)\s+繁体.*|"
    r"网友标记AI比例\s*[:：]\s*\d+%.*|"
    r"回复\s*[:：].{1,300}|"
    r"\[\s*(?:手机扫描浏览分享|返回主帖|返回.+?首页|联系我们|Contact us)\s*\]|"
    r"(?:上一[章页]\s*[|｜/]\s*下一[章页]|"
    r"上一[章页]|下一[章页]|返回目录|打印|收藏|回复|举报|分享)"
    r")",
    re.IGNORECASE,
)
FORUM_EDIT_PREFIX_RE = re.compile(r"(?:[*＊]{1,2}\s*)?[贴貼帖版]\s*主\s*[:：]")
FORUM_EDIT_RE = re.compile(
    FORUM_EDIT_PREFIX_RE.pattern + r"\s*"
    r"(?=\S)[^:。！？“”「」『』\r\n]{1,100}?[于於]\s*"
    r"(?P<stamp>\d{4}\s*(?:"
    r"(?P<sep>[-_/.])\s*\d{1,2}\s*(?P=sep)\s*\d{1,2}\s+|"
    r"年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*)"
    r"\d{1,2}\s*:\s*\d{1,2}\s*:\s*\d{1,2})\s*"
    r"[编編]\s*[辑輯](?:\s*\*{1,2})?"
)
ALICESW_INFO_LINE_RE = re.compile(
    r"[\ue000-\uf8ff]\s*.{1,160}?[\ue000-\uf8ff]\s*.{1,100}?"
    r"[\ue000-\uf8ff]\s*\d+\s*字\s*[\ue000-\uf8ff]\s*"
    r"\d{4}[-_/]\d{1,2}[-_/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?"
)
FORUM_ARTICLE_TITLE_LINE_RE = re.compile(
    r"^【[^】\n]{1,160}】\s*"
    r"(?:[（(][^）)\n]{1,160}[）)])?"
    r"(?:\s*(?:作者|原作)\s*[：:].{1,100})?$"
)
FORUM_ARTICLE_METADATA_LINE_RE = re.compile(
    r"(?:"
    r"(?:作者|原作)\s*[：:]\s*\S.{0,100}|"
    r"\d{4}[/_-]\d{1,2}[/_-]\d{1,2}\s*发表于\s*[：:].{0,160}|"
    r"字数\s*[：:]\s*[0-9,，]+(?:\s*字)?|"
    r"标签\s*[：:]\s*\S.{0,160}"
    r")"
)
PARAGRAPH_END_RE = re.compile(
    r"(?:(?:[。！？!?]|……|[…]{2,})[」』）)”’】\]》]?|[」』）)”’])$"
)
SOFT_LINE_END_RE = re.compile(r"[，、；;：:,]$")
SKIP_TAGS = {"script", "style", "noscript", "svg", "canvas", "form", "button", "iframe"}
BLOCK_TAGS = {"p", "div", "br", "li", "blockquote", "h1", "h2", "h3", "h4", "article", "section", "tr", "pre"}
SUBHEADING_PREFIX = "[[_NOVEL_ARCHIVER_H2_]]"
EXPLICIT_HEADING_PREFIX = "[[_NOVEL_ARCHIVER_CHAPTER_]]"
AUTHOR_NOTE_RAW_PREFIX = "[[_NOVEL_ARCHIVER_AUTHOR_NOTE_RAW_]]"
AUTHOR_NOTE_HEAD_PREFIX = "[[_NOVEL_ARCHIVER_AUTHOR_NOTE_HEAD_]]"
AUTHOR_NOTE_TAIL_PREFIX = "[[_NOVEL_ARCHIVER_AUTHOR_NOTE_TAIL_]]"
CLEANUP_MARKER_PREFIX = "[[_NOVEL_ARCHIVER_CLEANUP_"
CLEANUP_MARKER_RE = re.compile(
    r"^\[\[_NOVEL_ARCHIVER_CLEANUP_(?P<key>[0-9a-f]{16})(?P<inline>_inline)?_\]\]$"
)
AUTHOR_NOTE_RE = re.compile(
    r"^(?:P\s*\.?\s*S\s*\.?|作者(?:有)?话|作者的话|作者按|笔者按|题外话)\s*[：:]",
    re.IGNORECASE,
)
TOC_ORDINAL_RE = re.compile(
    r"第\s*(?P<number>[0-9０-９一二三四五六七八九十百千两〇零]+"
    r"(?:\s*[-－—~～至到]\s*[0-9０-９一二三四五六七八九十百千两〇零]+)?)\s*"
    r"(?P<unit>部|卷|篇|回|话|章|节|集)"
)
TOC_LEVEL_GAP_RE = re.compile(
    r"^[\s　·•/|｜:：—–-]*"
    r"(?:[（(\[]\s*(?:上|中|下|前|后|续|完|"
    r"[0-9０-９一二三四五六七八九十]+)\s*[）)\]])?"
    r"[\s　·•/|｜:：—–-]*$"
)
TOC_NUMERIC_SUBSECTION_RE = re.compile(
    r"^[0-9０-９]{1,4}\s*[、.．:：)）-]\s*\S"
)
TOC_PAREN_SUBSECTION_RE = re.compile(
    r"^[（(]\s*(?P<start>[0-9０-９]{1,4})"
    r"(?:\s*[-－—~～至到]\s*(?P<end>[0-9０-９]{1,4}))?"
    r"\s*[）)]"
)
REVIEW_BOOK_RE = re.compile(r"^<<<书名：(?P<title>.+?)>>>\s*$")
REVIEW_AUTHOR_RE = re.compile(r"^<<<作者：(?P<author>.*?)>>>\s*$")
REVIEW_SOURCE_RE = re.compile(r"^<<<来源网址：(?P<source>.*?)>>>\s*$")
REVIEW_STATUS_RE = re.compile(r"^<<<完结状态：(?P<status>.*?)>>>\s*$")
REVIEW_DESCRIPTION_START = "<<<简介开始>>>"
REVIEW_DESCRIPTION_END = "<<<简介结束>>>"
MANUAL_LINK_SECTION_START = "# ---------- 错误/遗漏网页链接校对 ----------"
MANUAL_LINK_SECTION_END = "# ---------- 错误/遗漏网页链接校对结束 ----------"
MERGE_SECTION_START = "# ---------- 交互合并章节记录 ----------"
MERGE_SECTION_END = "# ---------- 交互合并章节记录结束 ----------"
RANGE_SUGGESTION_START = "# ---------- 自动范围拆章建议（脚本刷新） ----------"
RANGE_SUGGESTION_END = "# ---------- 自动范围拆章建议结束 ----------"
REVIEW_CACHE_RE = re.compile(r"^<<<正文缓存：(?P<name>.+?)>>>\s*$")
REVIEW_MANUAL_LINK_RE = re.compile(
    r"^<<<补抓链接(?:\s+\d+)?\s*[：:]\s*(?P<url>.*?)>>>\s*$"
)
REVIEW_CLEANUP_RE = re.compile(
    r"^<<<清理项\s+(?P<key>[0-9a-f]{16})\s*[：:]\s*"
    r"(?P<action>删除|保留)\s*>>>"
)
REVIEW_MERGE_RE = re.compile(r"^<<<合并操作：(?P<data>\{.*\})>>>\s*$")
REVIEW_SPLIT_RE = re.compile(r"^<<<拆分操作：(?P<data>\{.*\})>>>\s*$")
FORUM_INSTALLMENT_RE = re.compile(
    r"^\s*【(?P<work>[^】]{1,160})】\s*(?P<series>[^（(]{0,80}?)\s*"
    r"[（(]\s*(?P<token>[^）)]{1,60})\s*[）)](?P<suffix>.*)$"
)
INSTALLMENT_NUMBER_RE = re.compile(
    r"^(?:第\s*)?(?P<start>[0-9]+(?:\.[0-9]+)*)"
    r"(?P<start_phase>[上中下前后续改修]*)(?P<start_variant>[a-z]?)"
    r"(?:\s*(?:part|pt)\.?\s*(?P<start_part>[0-9]+))?"
    r"(?:\s*[-—~～至到]\s*(?P<end>[0-9]+(?:\.[0-9]+)*)"
    r"(?P<end_phase>[上中下前后续改修]*)(?P<end_variant>[a-z]?)"
    r"(?:\s*(?:part|pt)\.?\s*(?P<end_part>[0-9]+))?)?"
    r"(?:\s*[章节回话])?"
    r"(?:\s*(?P<finish>完结|全文完|全本|大结局|完|全|终))?"
    r"(?:\s*(?:待续|未完))?$",
    re.IGNORECASE,
)
INSTALLMENT_BRANCH_TOKEN_RE = re.compile(
    r"^(?P<branch>[^0-9０-９]{1,30}?(?:版|线))\s*"
    r"(?P<number>[0-9０-９].*)$",
    re.IGNORECASE,
)
CHINESE_INSTALLMENT_RE = re.compile(
    r"^[一二三四五六七八九十百千两〇零]+$"
)
PARALLEL_VERSION_PART_RE = re.compile(r"^.{1,30}(?:版|线)$", re.IGNORECASE)
ORDINAL_SERIES_TOKEN_RE = re.compile(
    r"^(?P<series>第\s*"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+\s*(?:部|卷|篇))"
    r"\s*[：:·—-]*\s*(?P<token>\S.*)$"
)
SPECIAL_SERIES_TOKEN_RE = re.compile(
    r"^(?P<series>番外(?:篇)?\s*"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+)"
    r"(?:\s*[：:]\s*(?P<title>\S.*?))?\s+"
    r"(?P<token>[0-9０-９].*)$"
)
INLINE_SPECIAL_RANGE_TOKEN_RE = re.compile(
    r"^(?P<series>番外(?:篇)?|彩蛋(?:篇)?)\s*[：:·—-]*\s*"
    r"(?P<token>[0-9０-９].*)$",
    re.IGNORECASE,
)
EASTER_EGG_HEADING_RE = re.compile(
    r"^彩蛋(?:篇)?\s*(?P<number>"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+)"
    r"(?:\s*[：:·—-]\s*(?P<title>\S.*))?$"
)
SPECIAL_SERIES_NUMBER_HEADING_RE = re.compile(
    r"^(?!【)(?P<label>\S{0,80}?(?:番外|彩蛋)(?:篇)?\s*"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+\S*?)"
    r"\s*[（(]\s*(?P<number>"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+)\s*[）)]$"
)
SPECIAL_PHASE_HEADING_RE = re.compile(
    r"^(?!【)(?P<label>\S{0,100}?(?:番外|彩蛋)(?:篇)?\s*"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+\S*?)"
    r"\s*[（(]\s*(?P<phase>上|中|下)\s*[）)]$"
)
VOLUME_HASH_HEADING_RE = re.compile(
    r"^(?P<volume>第\s*"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+\s*卷)"
    r"\s*[：:]?\s*(?P<volume_title>[^#＃\n]{0,80}?)\s*[#＃]\s*"
    r"(?P<chapter_number>"
    r"[0-9０-９一二三四五六七八九十百千两〇零]+)"
    r"\s*(?P<chapter_title>\S.*)?$"
)


@dataclass
class Link:
    url: str
    text: str
    order: int
    kind: str = "inline"
    post_body: str = field(default="", repr=False)
    source_title: str = field(default="", repr=False)
    page_summary: tuple[int, int, int | None, bool] | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Cool18SearchEntry:
    url: str
    board: str
    subject: str
    posted_at: str
    order: int
    poster: str = ""


@dataclass(frozen=True)
class InstallmentMetadata:
    series_path: tuple[str, ...]
    leaf_path: tuple[str, ...]
    numeric_start: int | None
    numeric_end: int | None
    fallback_title: str
    sort_start: tuple[int, ...] | None
    sort_end: tuple[int, ...] | None
    phase_order: int
    subpart: int
    navigation_only: bool


@dataclass
class TocNode:
    label: str
    href: str
    children: list["TocNode"] = field(default_factory=list)


@dataclass
class DownloadedPage:
    link_text: str
    page_title: str
    part_label: str | None
    chapters: list[tuple[str, str]]
    default_part_eligible: bool = True
    supplementary_collection: bool = False


@dataclass
class BookMetadata:
    title: str
    author: str = ""
    description: str = ""
    source_url: str = ""
    status: str = ""


COMPLETION_STATUS_LABELS = {
    "completed": "已完结",
    "ongoing": "连载中",
    "unknown": "未知",
}
_COMPLETED_MARKER_RE = re.compile(
    r"(?:[（(\[【][^）)\]】]*?(?:\s|\d|^)(?:已?完结|全文完|全本|完本|大结局|完|全|终)\s*[）)\]】]"
    r"|(?:^|[\s·|｜\-—/])(?:已?完结|全文完|全本|完本|大结局|完)\s*$)"
)
_ONGOING_MARKER_RE = re.compile(
    r"(?:[（(\[【][^）)\]】]*?(?:\s|\d|^)(?:连载中?|更新中|未完待续|待续|未完)\s*[）)\]】]"
    r"|(?:^|[\s·|｜\-—/])(?:连载中?|更新中|未完待续|待续|未完)\s*$)"
)
_STATUS_HEADER_RE = re.compile(
    r"^(?:状态|连载状态|进度|完结状态)\s*[：:]\s*(?P<value>\S.{0,40})$"
)
_COMPLETED_TAIL_RE = re.compile(
    r"^[（(\[【]?\s*(?:全文完|已?完结|全本|完本|大结局|剧终|本书完)\s*[）)\]】]?[。！!]*$"
)
_ONGOING_TAIL_RE = re.compile(
    r"^[（(\[【]?\s*(?:未完待续|待续|未完|连载中?|下回分解)\s*[）)\]】]?[。！!…]*$"
)


def safe_external_url(url: str) -> str:
    """Return a clean http(s) URL, or an empty string if unsafe/invalid."""
    if not isinstance(url, str):
        return ""
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        return ""
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return cleaned


def normalize_completion_status(value: str) -> str:
    """Normalize user or scraped completion status to completed/ongoing/unknown."""
    if not isinstance(value, str):
        return "unknown"
    cleaned = re.sub(r"\s+", "", value).lower()
    if cleaned in {"completed", "已完结", "完结", "全本", "全文完", "完本", "大结局", "完"}:
        return "completed"
    if cleaned in {"ongoing", "连载中", "连载", "未完", "待续", "未完待续", "更新中"}:
        return "ongoing"
    return "unknown"


def completion_status_label(status: str) -> str:
    return COMPLETION_STATUS_LABELS[normalize_completion_status(status)]


def infer_completion_status(
    raw_title: str = "",
    metadata_text: str = "",
    links: Iterable[object] = (),
    chapters: Iterable[tuple[str, str]] = (),
    page_titles: Iterable[str] = (),
) -> str:
    """Detect completion status from titles, headers, links, and chapter endings."""
    link_labels: list[str] = []
    for item in links:
        if isinstance(item, str):
            link_labels.append(item)
        else:
            for attr in ("source_title", "text", "subject"):
                val = getattr(item, attr, "")
                if isinstance(val, str) and val.strip():
                    link_labels.append(val)

    # Latest installment (links / downloaded page titles / final chapter) wins over opening preamble.
    installment_status = "unknown"
    for label in [*reversed(link_labels), *reversed(list(page_titles))]:
        text = str(label or "").strip()
        if not text:
            continue
        if _COMPLETED_MARKER_RE.search(text):
            return "completed"
        if installment_status == "unknown" and _ONGOING_MARKER_RE.search(text):
            installment_status = "ongoing"

    chapter_list = list(chapters)
    for title, body in reversed(chapter_list):
        if _COMPLETED_MARKER_RE.search(title):
            return "completed"
        if installment_status == "unknown" and _ONGOING_MARKER_RE.search(title):
            installment_status = "ongoing"
        tail_lines = [line.strip() for line in body.splitlines() if line.strip()][-8:]
        for line in reversed(tail_lines):
            if _COMPLETED_TAIL_RE.fullmatch(line):
                return "completed"
            if installment_status == "unknown" and _ONGOING_TAIL_RE.fullmatch(line):
                installment_status = "ongoing"
        break

    header_status = "unknown"
    lines = metadata_text.splitlines()
    for raw_line in lines[:40]:
        line = raw_line.strip()
        header = _STATUS_HEADER_RE.match(line)
        if header:
            normalized = normalize_completion_status(header.group("value"))
            if normalized != "unknown":
                header_status = normalized
                break
        if _COMPLETED_TAIL_RE.fullmatch(line):
            return "completed"
        if header_status == "unknown" and _ONGOING_TAIL_RE.fullmatch(line):
            header_status = "ongoing"
    if header_status != "unknown":
        return header_status

    if installment_status != "unknown":
        return installment_status

    title_text = str(raw_title or "").strip()
    if title_text:
        if _COMPLETED_MARKER_RE.search(title_text):
            return "completed"
        if _ONGOING_MARKER_RE.search(title_text):
            return "ongoing"

    for raw_line in reversed([ln.strip() for ln in lines if ln.strip()][-8:]):
        if _COMPLETED_TAIL_RE.fullmatch(raw_line):
            return "completed"
        if _ONGOING_TAIL_RE.fullmatch(raw_line):
            return "ongoing"
    return "unknown"


@dataclass
class CleanupCandidate:
    key: str
    text: str
    reason: str
    occurrences: int = 1


@dataclass(frozen=True)
class CleanTextAudit:
    text: str
    cleanup_candidates: tuple[CleanupCandidate, ...] = ()


@dataclass(frozen=True)
class ManualChapterRequest:
    title: str
    source_hint: int | None = None
    source_subindex: int | None = None


@dataclass(frozen=True)
class MergeOperation:
    positions: tuple[int, ...]
    title: str
    renumber: bool = True


@dataclass(frozen=True)
class SplitOperation:
    position: int
    titles: tuple[str, ...]
    source_title: str = ""


class ManualVerificationRequired(RuntimeError):
    """The site asked the user to complete an interactive verification."""


class PageParser(HTMLParser):
    """Collect links, title and readable text without requiring BeautifulSoup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[Link] = []
        self._anchor_href: str | None = None
        self._anchor_parts: list[str] = []
        self._order = 0
        self._skip_depth = 0
        self._preferred_depth = 0
        self._strict_content_depth = 0
        self._stack: list[tuple[str, bool, bool]] = []
        self.text: list[str] = []
        self.preferred_text: list[str] = []
        self.strict_content_text: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False
        self.heading_parts: list[str] = []
        self._heading_depth = 0
        self._pre_depth = 0
        self._post_depth = 0
        self._post_parts: list[str] | None = None
        self._ambiguous_post = False

    @staticmethod
    def _preferred(attrs: dict[str, str]) -> bool:
        marker = " ".join((attrs.get("id", ""), attrs.get("class", ""))).lower()
        return bool(re.search(r"(?:article|post|thread|content|entry|message|body|main|text)", marker))

    @staticmethod
    def _strict_content(attrs: dict[str, str]) -> bool:
        """Recognize a dedicated prose container, not its metadata wrapper."""
        marker = " ".join((attrs.get("id", ""), attrs.get("class", "")))
        return bool(
            re.search(
                r"(?:^|\s)(?:j_readContent|read-content|contson|content-section)(?:\s|$)",
                marker,
                re.IGNORECASE,
            )
        )

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = {k.lower(): (v or "") for k, v in attrs_list}
        if tag == "div" and (self._post_depth or "post-content" in attrs.get("class", "").split()):
            self._post_depth += 1
        if self._post_depth and not self._skip_depth:
            if tag == "pre":
                if self._post_parts is not None:
                    self._ambiguous_post = True
                self._post_parts = []
            elif self._pre_depth and self._post_parts is not None:
                if tag in {"br", "p"}:
                    self._post_parts.append("\n")
                elif tag not in {"b", "strong", "i", "em", "u", "font", "span"}:
                    # Links, forms and other markup need normal directory discovery.
                    self._ambiguous_post = True
        if tag in SKIP_TAGS:
            self._skip_depth += 1
        preferred = self._preferred(attrs) or tag in {"article", "main"}
        strict_content = self._strict_content(attrs)
        self._stack.append((tag, preferred, strict_content))
        if preferred:
            self._preferred_depth += 1
        if strict_content:
            self._strict_content_depth += 1
        if tag == "a" and self._skip_depth == 0:
            self._anchor_href = attrs.get("href")
            self._anchor_parts = []
        if tag == "title":
            self._in_title = True
        if tag in {"h1", "h2"}:
            self._heading_depth += 1
        if tag == "pre":
            self._pre_depth += 1
        if tag in BLOCK_TAGS:
            self._break()

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._post_depth:
            self._post_depth -= 1
        if tag == "a" and self._anchor_href is not None:
            self.links.append(Link(self._anchor_href, " ".join(self._anchor_parts).strip(), self._order))
            self._order += 1
            self._anchor_href = None
        if tag == "title":
            self._in_title = False
        if tag in {"h1", "h2"} and self._heading_depth:
            self._heading_depth -= 1
        if tag == "pre" and self._pre_depth:
            self._pre_depth -= 1
        if tag in BLOCK_TAGS:
            self._break()
        if self._stack:
            open_tag, preferred, strict_content = self._stack.pop()
            if preferred:
                self._preferred_depth = max(0, self._preferred_depth - 1)
            if strict_content:
                self._strict_content_depth = max(0, self._strict_content_depth - 1)
            if open_tag in SKIP_TAGS:
                self._skip_depth = max(0, self._skip_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._pre_depth and not self._skip_depth:
            if self._post_depth and self._post_parts is not None:
                self._post_parts.append(data)
            for raw_line in data.splitlines():
                normalized_line = re.sub(r"[ \t\f\v]+", " ", raw_line).strip()
                if normalized_line:
                    if self._anchor_href is not None:
                        self._anchor_parts.append(normalized_line)
                    self.text.append(normalized_line)
                    if self._preferred_depth:
                        self.preferred_text.append(normalized_line)
                    if self._strict_content_depth:
                        self.strict_content_text.append(normalized_line)
                self._break()
            return
        normalized = re.sub(r"\s+", " ", data).strip()
        if not normalized:
            return
        if self._anchor_href is not None:
            self._anchor_parts.append(normalized)
        if self._in_title:
            self.title_parts.append(normalized)
        if self._heading_depth:
            self.heading_parts.append(normalized)
        if not self._skip_depth:
            self.text.append(normalized)
            if self._preferred_depth:
                self.preferred_text.append(normalized)
            if self._strict_content_depth:
                self.strict_content_text.append(normalized)

    def _break(self) -> None:
        if not self._skip_depth:
            self.text.append("\n")
            if self._preferred_depth:
                self.preferred_text.append("\n")
            if self._strict_content_depth:
                self.strict_content_text.append("\n")

    @staticmethod
    def joined(parts: Iterable[str]) -> str:
        value = " ".join(parts)
        value = re.sub(r" *\n *", "\n", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
        return value.strip()

    @property
    def title(self) -> str:
        return " ".join(self.heading_parts).strip() or " ".join(self.title_parts).strip()

    def standalone_post(self) -> str:
        """Accept a single, explicitly delimited prose block without guessing from page chrome."""
        if not self.heading_parts or not self._post_parts or self._ambiguous_post or self._pre_depth:
            return ""
        lines = [line.strip() for line in "".join(self._post_parts).splitlines() if line.strip()]
        body = "\n".join(lines)
        if len(lines) < 2 or len(body) < 100:
            return ""
        if re.search(r"(?:请先登录|登录后(?:可见|查看|阅读)|需要登录|权限不足|sign in to (?:read|view))", body, re.I):
            return ""
        return body

    @property
    def readable_text(self) -> str:
        strict_content = self.joined(self.strict_content_text)
        preferred = self.joined(self.preferred_text)
        all_text = self.joined(self.text)
        # AliceSW and similar readers expose the prose in a dedicated
        # `read-content` element.  Its surrounding `read-main` wrapper also
        # contains the book/author/word-count bar and chapter navigation.
        if len(strict_content) >= 30:
            return strict_content
        # A marked content/post container is more reliable than the full page.
        # The low threshold still permits flash fiction and short test chapters.
        return preferred if len(preferred) >= 30 else all_text


def decode_response(raw: bytes, content_type: str) -> str:
    charset_match = re.search(r"charset=([\w.-]+)", content_type, re.I)
    encodings = [charset_match.group(1)] if charset_match else []
    encodings += ["utf-8", "gb18030", "big5"]
    for encoding in encodings:
        if not encoding:
            continue
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            pass
    return raw.decode("utf-8", errors="replace")


def ensure_not_verification_page(html_text: str, url: str) -> None:
    """Stop immediately when a response is a CAPTCHA/challenge page."""
    title_match = re.search(r"<title[^>]*>(?P<title>.*?)</title>", html_text, re.I | re.S)
    page_title = (
        re.sub(r"<[^>]+>", " ", html.unescape(title_match.group("title"))).strip()
        if title_match
        else ""
    )
    structural_challenge = re.search(
        r"(?:"
        r"(?:id|class|name)=[\"'][^\"']*(?:captcha|verify[-_ ]?code|geetest)[^\"']*[\"']|"
        r"cf-chl-|challenges\.cloudflare\.com|"
        r"<form[^>]+(?:captcha|verify|challenge)"
        r")",
        html_text,
        re.IGNORECASE,
    )
    challenge_title = re.search(
        r"(?:验证码|人机验证|安全验证|访问验证|访问受限|Just a moment|Attention Required)",
        page_title,
        re.IGNORECASE,
    )
    explicit_prompt = re.search(
        r"(?:请输入|请完成|请通过).{0,20}(?:验证码|人机验证|安全验证)",
        html_text,
        re.IGNORECASE,
    )
    if structural_challenge or challenge_title or explicit_prompt:
        raise ManualVerificationRequired(
            "检测到网站验证码或人机验证，已立即停止批量读取。\n"
            f"请先在浏览器中打开并完成验证：{url}\n"
            "验证完成后重新运行脚本；脚本不会尝试绕过验证码。"
        )


def is_cool18_url(url: str) -> bool:
    """Return True when the URL targets Cool18 or one of its subdomains."""
    hostname = (urlsplit(url).hostname or "").lower()
    return hostname == "cool18.com" or hostname.endswith(".cool18.com")


def is_cool18_site_search_url(url: str) -> bool:
    """Return True when the URL targets Cool18's site-wide search.php page."""
    if not is_cool18_url(url):
        return False
    return urlsplit(url).path.lower().rstrip("/") == "/search.php"


def is_cool18_threadsearch_url(url: str) -> bool:
    """Return True when the URL targets a Cool18 board's threadsearch page."""
    if not is_cool18_url(url):
        return False
    parts = urlsplit(url)
    path = parts.path.lower().rstrip("/")
    if not re.fullmatch(r"/[a-z0-9_-]+(?:/index\.php)?", path):
        return False
    query = {k.lower(): v.strip().lower() for k, v in parse_qsl(parts.query, keep_blank_values=True)}
    act = query.get("act", "")
    if act == "threadsearch":
        return True
    return query.get("action", "") == "search" and act in {"", "threadsearch"}


def is_cool18_search_url(url: str) -> bool:
    """Return True when the URL targets Cool18's site-wide or board search page."""
    return is_cool18_site_search_url(url) or is_cool18_threadsearch_url(url)


def cool18_thread_key(url: str) -> tuple[str, str] | None:
    """Return a normalized (board, tid) identity for Cool18 thread URLs."""
    if not is_cool18_url(url):
        return None
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    tid = query.get("tid", "").strip()
    if not tid.isdigit():
        return None
    board = parts.path.lower().strip("/").split("/", 1)[0]
    return board, tid


def same_site_host(base_url: str, target_url: str) -> bool:
    """Allow cool18.com and www.cool18.com aliases while keeping other hosts strict."""
    base_host = urlsplit(base_url).netloc.lower()
    target_host = urlsplit(target_url).netloc.lower()
    if target_host == base_host:
        return True
    if is_cool18_url(base_url) and is_cool18_url(target_url):
        base_bare = (urlsplit(base_url).hostname or "").lower().removeprefix("www.")
        target_bare = (urlsplit(target_url).hostname or "").lower().removeprefix("www.")
        return base_bare == "cool18.com" and target_bare == "cool18.com"
    return False


class Cool18SearchParser(HTMLParser):
    """Parse Cool18 search result entries and pagination links cleanly."""

    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.entries: list[Cool18SearchEntry] = []
        self.current_page: int | None = None
        self.total_pages: int | None = None
        self.next_url: str | None = None
        self.page_urls: dict[int, str] = {}
        self._content_depth = 0
        self._pager_depth = 0
        self._in_li = False
        self._entry_href: str | None = None
        self._paragraphs: list[tuple[str, list[str]]] = []
        self._current_para: tuple[str, list[str]] | None = None
        self._loose_parts: list[str] = []
        self._in_pager_span = False
        self._pager_span_parts: list[str] = []
        self._order = 0

    @staticmethod
    def _clean_segment(text: str) -> str:
        collapsed = re.sub(r"\s+", " ", text).strip()
        return re.sub(
            r"【\s*([^】]*?)\s*】",
            lambda match: f"【{match.group(1).strip()}】",
            collapsed,
        )

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = {k.lower(): (v or "") for k, v in attrs_list}
        classes = set(attrs.get("class", "").split())
        if tag == "div":
            if self._pager_depth:
                self._pager_depth += 1
            elif "search-page" in classes:
                self._pager_depth = 1
            elif self._content_depth:
                self._content_depth += 1
            elif "search-content" in classes:
                self._content_depth = 1
        if self._pager_depth:
            if tag == "span":
                self._in_pager_span = True
                self._pager_span_parts = []
            elif tag == "a":
                href = attrs.get("href", "").strip()
                if href and not href.startswith(("javascript:", "mailto:", "#")):
                    absolute = urljoin(self.page_url, href)
                    if "page-icon" in classes and "right" in classes:
                        self.next_url = absolute
                    query = dict(parse_qsl(urlsplit(absolute).query, keep_blank_values=True))
                    page_token = query.get("p", "").strip()
                    if page_token.isdigit():
                        self.page_urls.setdefault(int(page_token), absolute)
            return
        if not self._content_depth:
            return
        if tag == "li":
            self._in_li = True
        elif tag == "a" and self._in_li and self._entry_href is None:
            href = attrs.get("href", "").strip()
            if href and not href.startswith(("javascript:", "mailto:", "#")):
                self._entry_href = urljoin(self.page_url, href)
                self._paragraphs = []
                self._current_para = None
                self._loose_parts = []
        elif tag == "p" and self._entry_href is not None:
            self._current_para = (attrs.get("class", ""), [])

    def handle_endtag(self, tag: str) -> None:
        if self._pager_depth:
            if tag == "span" and self._in_pager_span:
                self._in_pager_span = False
                span_text = "".join(self._pager_span_parts)
                match = re.search(r"第\s*(\d+)\s*/\s*(\d+)\s*页", span_text)
                if match:
                    self.current_page = int(match.group(1))
                    self.total_pages = int(match.group(2))
            elif tag == "div":
                self._pager_depth -= 1
            return
        if not self._content_depth:
            return
        if tag == "p" and self._current_para is not None:
            cls, parts = self._current_para
            self._paragraphs.append((cls, parts))
            self._current_para = None
        elif tag == "a" and self._entry_href is not None:
            if self._current_para is not None:
                self._paragraphs.append(self._current_para)
                self._current_para = None
            board = ""
            posted_at = ""
            subject_parts: list[str] = []
            for cls, parts in self._paragraphs:
                text = self._clean_segment("".join(parts))
                if not text:
                    continue
                cls_tokens = set(cls.split())
                board_match = re.fullmatch(r"【(?P<board>[^】]{1,30})】", text)
                if not board and board_match:
                    board = board_match.group("board").strip()
                elif not posted_at and ("lr" in cls_tokens or re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:\s+\d{2}:\d{2})?", text)):
                    posted_at = text
                else:
                    subject_parts.append(text)
            subject = " ".join(subject_parts).strip()
            if not subject:
                subject = self._clean_segment("".join(self._loose_parts))
            if subject:
                self.entries.append(
                    Cool18SearchEntry(
                        url=canonical_url(self._entry_href),
                        board=board,
                        subject=subject,
                        posted_at=posted_at,
                        order=self._order,
                    )
                )
                self._order += 1
            self._entry_href = None
        elif tag == "li":
            self._in_li = False
        elif tag == "div":
            self._content_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._pager_depth and self._in_pager_span:
            self._pager_span_parts.append(data)
            return
        if self._entry_href is None:
            return
        if self._current_para is not None:
            self._current_para[1].append(data)
        else:
            self._loose_parts.append(data)


def _normalize_cool18_threadsearch_date(raw_text: str) -> str:
    """Normalize Cool18 board threadsearch dates such as MM/DD/YY to YYYY-MM-DD."""
    cleaned = re.sub(r"\s+", " ", raw_text).strip()
    if not cleaned:
        return ""
    slash = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", cleaned)
    if slash:
        month, day, year_token = int(slash.group(1)), int(slash.group(2)), slash.group(3)
        year = int(year_token)
        if len(year_token) == 2:
            year += 2000 if year < 70 else 1900
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"
    iso = re.search(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s+\d{2}:\d{2})?", cleaned)
    if iso:
        return iso.group(0).replace("/", "-")
    return cleaned


class Cool18ThreadSearchParser(HTMLParser):
    """Parse Cool18 board threadsearch result entries and pagination bar."""

    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.entries: list[Cool18SearchEntry] = []
        self.current_page: int | None = None
        self.total_pages: int | None = None
        self.next_url: str | None = None
        self.page_urls: dict[int, str] = {}
        self._list_depth = 0
        self._pager_depth = 0
        self._pager_tag = ""
        self._in_li = False
        self._entry_href: str | None = None
        self._in_entry_link = False
        self._in_poster = False
        self._in_date = False
        self._entry_parts: list[str] = []
        self._poster_parts: list[str] = []
        self._date_parts: list[str] = []
        self._loose_after_link: list[str] = []
        self._in_pager_span = False
        self._pager_span_parts: list[str] = []
        self._pager_link_href: str | None = None
        self._pager_link_parts: list[str] = []
        self._order = 0

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = {k.lower(): (v or "") for k, v in attrs_list}
        classes = set(attrs.get("class", "").split())
        if tag in {"nav", "div"}:
            if self._pager_depth:
                if tag == self._pager_tag:
                    self._pager_depth += 1
            elif "pagination-bar" in classes:
                self._pager_depth = 1
                self._pager_tag = tag
        elif tag == "ul":
            if self._list_depth:
                self._list_depth += 1
            elif "thread-list" in classes:
                self._list_depth = 1

        if self._pager_depth:
            if tag == "span":
                self._in_pager_span = True
                self._pager_span_parts = []
            elif tag == "a":
                href = attrs.get("href", "").strip()
                if href and not href.startswith(("javascript:", "mailto:", "#")):
                    absolute = urljoin(self.page_url, href)
                    if "next" in classes:
                        self.next_url = absolute
                    else:
                        self._pager_link_href = absolute
                        self._pager_link_parts = []
                    query = {k.lower(): v for k, v in parse_qsl(urlsplit(absolute).query, keep_blank_values=True)}
                    page_token = query.get("p", "").strip()
                    if page_token.isdigit() and int(page_token) >= 1:
                        self.page_urls.setdefault(int(page_token), absolute)
            return

        if not self._list_depth:
            return
        if tag == "li":
            self._in_li = True
            self._entry_href = None
            self._in_entry_link = False
            self._in_poster = False
            self._in_date = False
            self._entry_parts = []
            self._poster_parts = []
            self._date_parts = []
            self._loose_after_link = []
        elif tag == "a" and self._in_li and self._entry_href is None:
            href = attrs.get("href", "").strip()
            if href and not href.startswith(("javascript:", "mailto:", "#")):
                absolute = urljoin(self.page_url, href)
                if cool18_thread_key(absolute) is not None or "threadview" in absolute.lower():
                    self._entry_href = absolute
                    self._in_entry_link = True
        elif tag == "font" and self._in_li and self._entry_href is not None and not self._in_entry_link:
            self._in_poster = True
        elif tag == "i" and self._in_li and self._entry_href is not None and not self._in_entry_link:
            self._in_date = True

    def handle_endtag(self, tag: str) -> None:
        if self._pager_depth:
            if tag == "span" and self._in_pager_span:
                self._in_pager_span = False
                span_text = "".join(self._pager_span_parts)
                slash_match = re.search(r"第\s*(\d+)\s*/\s*(\d+)\s*页", span_text)
                if slash_match:
                    self.current_page = int(slash_match.group(1))
                    self.total_pages = int(slash_match.group(2))
                else:
                    page_match = re.search(r"第\s*(\d+)\s*页", span_text)
                    if page_match:
                        self.current_page = int(page_match.group(1))
            elif tag == "a" and self._pager_link_href is not None:
                link_text = re.sub(r"\s+", "", "".join(self._pager_link_parts))
                if not self.next_url and link_text in {"下一页", "下页", "Next"}:
                    self.next_url = self._pager_link_href
                self._pager_link_href = None
                self._pager_link_parts = []
            elif tag == self._pager_tag:
                self._pager_depth -= 1
                if self._pager_depth == 0:
                    self._pager_tag = ""
            return

        if not self._list_depth:
            return
        if tag == "a" and self._in_entry_link:
            self._in_entry_link = False
        elif tag == "font" and self._in_poster:
            self._in_poster = False
        elif tag == "i" and self._in_date:
            self._in_date = False
        elif tag == "li" and self._in_li:
            if self._entry_href is not None:
                subject = Cool18SearchParser._clean_segment("".join(self._entry_parts))
                poster = Cool18SearchParser._clean_segment("".join(self._poster_parts))
                raw_date = Cool18SearchParser._clean_segment("".join(self._date_parts))
                if not raw_date and self._loose_after_link:
                    raw_date = Cool18SearchParser._clean_segment("".join(self._loose_after_link))
                posted_at = _normalize_cool18_threadsearch_date(raw_date)
                if subject:
                    self.entries.append(
                        Cool18SearchEntry(
                            url=canonical_url(self._entry_href),
                            board="",
                            subject=subject,
                            posted_at=posted_at,
                            order=self._order,
                            poster=poster,
                        )
                    )
                    self._order += 1
            self._in_li = False
            self._entry_href = None
        elif tag == "ul":
            self._list_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._pager_depth:
            if self._in_pager_span:
                self._pager_span_parts.append(data)
            elif self._pager_link_href is not None:
                self._pager_link_parts.append(data)
            return
        if not self._in_li:
            return
        if self._in_entry_link:
            self._entry_parts.append(data)
        elif self._in_poster:
            self._poster_parts.append(data)
        elif self._in_date:
            self._date_parts.append(data)
        elif self._entry_href is not None:
            self._loose_after_link.append(data)


def fetch(url: str, timeout: int, retries: int) -> str:
    last_error: Exception | None = None
    prefer_curl = is_cool18_url(url)
    for attempt in range(retries + 1):
        # cool18 is intermittently incompatible with Python 3.9's TLS/read
        # stack on macOS. Use the system curl client first for this host.
        if prefer_curl:
            try:
                document = fetch_with_curl(url, timeout)
                ensure_not_verification_page(document, url)
                return document
            except ManualVerificationRequired:
                raise
            except RuntimeError as curl_error:
                last_error = curl_error
        try:
            request = Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7"})
            with urlopen(request, timeout=timeout) as response:
                document = decode_response(response.read(), response.headers.get("Content-Type", ""))
                ensure_not_verification_page(document, url)
                return document
        except (HTTPError, URLError, TimeoutError, socket.timeout, ssl.SSLError, OSError, HTTPException) as error:
            last_error = error
            # Some older sites reject the TLS implementation bundled with Python on macOS.
            # curl uses the system TLS stack and is included with current macOS and Windows.
            if not prefer_curl:
                try:
                    return fetch_with_curl(url, timeout)
                except RuntimeError as curl_error:
                    last_error = RuntimeError(f"Python 网络连接失败：{error}；curl 备用连接也失败：{curl_error}")
            if attempt < retries:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"无法下载 {url}: {last_error}")


def fetch_with_curl(url: str, timeout: int) -> str:
    curl = shutil.which("curl")
    if not curl:
        raise RuntimeError("系统未找到 curl")
    command = [
        curl, "--location", "--silent", "--show-error", "--fail", "--compressed",
        "--retry", "3", "--retry-all-errors",
        "--connect-timeout", str(min(timeout, 15)), "--max-time", str(timeout),
        "--user-agent", USER_AGENT, "--header", "Accept-Language: zh-CN,zh;q=0.9,en;q=0.7", url,
    ]
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=timeout + 5)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"curl 超时：{error}") from error
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(message or f"curl 退出代码 {result.returncode}")
    return decode_response(result.stdout, "")


def canonical_url(url: str) -> str:
    parts = urlsplit(url)
    # Fragments are never relevant to chapter downloads; stripping them also deduplicates menu links.
    query = urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


CN_NUMBERS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def number_token_value(token: str) -> int:
    token = token.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if token.isdigit():
        return int(token)
    total = current = 0
    units = {"十": 10, "百": 100, "千": 1000}
    for char in token:
        if char in units:
            current = max(current, 1) * units[char]
            total += current
            current = 0
        else:
            current = current * 10 + CN_NUMBERS.get(char, 0)
    return total + current


def chapter_number(text: str) -> int | None:
    installment = parse_installment_link(text)
    if installment and installment.numeric_start is not None:
        return installment.numeric_start
    range_match = CHAPTER_RANGE_RE.search(text)
    if range_match:
        return number_token_value(range_match.group(1))
    match = re.search(r"第\s*([0-9０-９]+|[一二三四五六七八九十百千两〇零]+)", text)
    if not match:
        match = re.search(r"(?:chapter|chap\.?|part)\s*(\d+)", text, re.I)
    if match:
        return number_token_value(match.group(1))
    single_match = CHAPTER_SINGLE_RE.search(text)
    if single_match:
        return number_token_value(single_match.group(1))
    return None


def is_chapter_label(text: str) -> bool:
    return bool(
        CHAPTER_RE.search(text)
        or CHAPTER_RANGE_RE.search(text)
        or CHAPTER_SINGLE_RE.search(text)
        or SPECIAL_CHAPTER_RE.search(text)
        or IF_ROUTE_RE.search(unicodedata.normalize("NFKC", text))
        or parse_installment_link(text)
    )


def detect_hard_wrap_width(lines: list[str]) -> int | None:
    """Detect forum text wrapped at a nearly fixed character width."""
    if len(lines) < 20:
        return None
    lengths = [len(line) for line in lines]
    candidates = []
    for width in range(20, 101):
        density = sum(abs(length - width) <= 2 for length in lengths) / len(lengths)
        candidates.append((density, width))
    density, width = max(candidates)
    # Ordinary prose paragraphs have varied lengths. A tight five-character
    # window containing at least 16% of all lines is a strong fixed-wrap signal.
    return width if density >= 0.16 else None


def is_forum_edit(line: str) -> bool:
    """Match a complete edit notice without normalizing the stored text."""
    if len(line) > 160 or "主" not in line or len(line.splitlines()) != 1:
        return False
    match = FORUM_EDIT_RE.fullmatch(unicodedata.normalize("NFKC", line).strip())
    if not match:
        return False
    try:
        datetime(*map(int, re.findall(r"\d+", match["stamp"])))
    except ValueError:
        return False
    return True


def is_structural_line(line: str) -> bool:
    """Return True for headings and metadata that must never join prose."""
    if (
        line.startswith(AUTHOR_NOTE_RAW_PREFIX)
        or line.startswith(AUTHOR_NOTE_HEAD_PREFIX)
        or line.startswith(AUTHOR_NOTE_TAIL_PREFIX)
        or CLEANUP_MARKER_RE.fullmatch(line)
        or FORUM_EDIT_PREFIX_RE.match(line)
    ):
        return True
    if (
        CHAPTER_HEADING_IN_LINE_RE.search(line)
        or special_heading_title(line)
        or MARKDOWN_HEADING_RE.fullmatch(line)
        or STORY_HEADING_RE.fullmatch(line)
        or NAMED_SECTION_HEADING_RE.fullmatch(line)
        or ZERO_PADDED_HEADING_RE.fullmatch(line)
        or VOLUME_HASH_HEADING_RE.fullmatch(line)
        or SERIES_PAREN_NUMERIC_HEADING_RE.fullmatch(line)
        or PAREN_SPECIAL_SERIES_NUMBER_HEADING_RE.fullmatch(line)
        or BARE_NUMERIC_MARKER_RE.fullmatch(line)
        or PLAIN_NUMERIC_MARKER_RE.fullmatch(line)
    ):
        return True
    if (
        CHAPTER_RANGE_RE.search(line)
        or PAREN_NUMERIC_HEADING_RE.fullmatch(line)
        or PART_ONLY_RE.fullmatch(line)
        or PART_INLINE_CHAPTER_RE.fullmatch(line)
    ):
        return True
    return bool(
        re.fullmatch(r"(?:【[^】]{1,80}】.*|作者[：:].{1,80}|第[一二三四五六七八九十百千两〇零0-9０-９]+卷.*)", line)
    )


def reflow_broken_lines(lines: list[str]) -> list[str]:
    """Join fixed-width and irregular visual wraps without flattening verse."""
    wrap_width = detect_hard_wrap_width(lines)
    if not lines:
        return lines
    is_fixed_width = wrap_width is not None
    reflowed: list[str] = []
    buffer = lines[0]
    previous_piece = lines[0]
    for line in lines[1:]:
        has_boundary = bool(PARAGRAPH_END_RE.search(previous_piece))
        if not is_fixed_width:
            # On ordinary pages, commas/semicolons/colons may mark poetry,
            # lists, or intentional lineation. Preserve those conservative
            # boundaries and only repair clear mid-word/mid-clause breaks.
            has_boundary = has_boundary or bool(SOFT_LINE_END_RE.search(previous_piece))
        should_join = (
            not has_boundary
            and (is_fixed_width or len(previous_piece) >= 8)
            and not is_structural_line(previous_piece)
            and not is_structural_line(line)
        )
        if should_join:
            buffer += line
        else:
            reflowed.append(buffer)
            buffer = line
        previous_piece = line
    reflowed.append(buffer)
    return reflowed


def metadata_sort_key(
    metadata: InstallmentMetadata,
    order: int,
) -> tuple[tuple[int, ...], int, int, tuple[int, ...], int]:
    start = metadata.sort_start or (10**9,)
    finish = metadata.sort_end or start
    return (start, metadata.phase_order, metadata.subpart, finish, order)


def special_chapter_stage(text: str) -> int:
    """Place front matter first and reflective back matter last."""
    candidate = normalize_digits(unicodedata.normalize("NFKC", text)).strip()
    candidate = re.sub(r"^【[^】]{1,160}】\s*", "", candidate).strip(" （([【:：—-")
    if PREFATORY_CHAPTER_RE.match(candidate):
        return 0
    if POSTSCRIPT_CHAPTER_RE.match(candidate):
        return 4
    if ENDING_CHAPTER_RE.match(candidate):
        return 2
    if IF_ROUTE_RE.search(candidate):
        return 3
    if SPECIAL_CHAPTER_RE.search(candidate):
        return 3
    return 1 if chapter_number(candidate) is not None else 5


def link_sort_key(
    link: Link,
) -> tuple[int, tuple[int, ...], int, int, tuple[int, ...], int]:
    if link.kind == "base":
        return (-1, (), -2, -1, (), link.order)
    metadata = parse_installment_link(link.text)
    if metadata:
        start, phase, subpart, finish, order = metadata_sort_key(metadata, link.order)
        return (1, start, phase, subpart, finish, order)
    stage = special_chapter_stage(link.text)
    number = chapter_number(link.text)
    fallback = (number,) if number is not None else (10**9,)
    return (stage, fallback, -2, -1, fallback, link.order)


def sort_unstructured_links(links: list[Link]) -> list[Link]:
    """Sort ordinary chapters and each named special series independently."""
    stages: dict[int, list[Link]] = {}
    for link in links:
        stages.setdefault(special_chapter_stage(link.text), []).append(link)

    ordered: list[Link] = []
    for stage in sorted(stages):
        items = stages[stage]
        if stage != 3:
            ordered.extend(sorted(items, key=link_sort_key))
            continue

        series: dict[str, list[tuple[Link, int | None]]] = {}
        for link in items:
            candidate = normalize_digits(unicodedata.normalize("NFKC", link.text)).strip()
            trailing = re.search(r"[（(]\s*(?P<number>[0-9]+)\s*[）)]\s*$", candidate)
            label = (
                candidate[:trailing.start()].strip(" ：:")
                if trailing
                else candidate
            )
            number = int(trailing.group("number")) if trailing else None
            series.setdefault(label, []).append((link, number))
        for _, entries in sorted(
            series.items(),
            key=lambda item: min(link.order for link, _ in item[1]),
        ):
            ordered.extend(
                link
                for link, _ in sorted(
                    entries,
                    key=lambda entry: (
                        entry[1] if entry[1] is not None else 10**9,
                        entry[0].order,
                    ),
                )
            )
    return ordered


def series_group_sort_key(
    item: tuple[tuple[str, ...], list[tuple[Link, InstallmentMetadata]]],
) -> tuple[int, int, int, int, tuple[str, ...]]:
    """Order explicit ordinal collections numerically, even for newest-first replies."""
    path, entries = item
    first_order = min(link.order for link, _ in entries)
    if not path:
        return (0, 0, 0, first_order, path)
    normalized = normalize_ordinal_numbers(path[-1])
    ordinal = re.match(r"^第(?P<number>[0-9]+)(?P<unit>部|卷|篇)(?:\s|$)", normalized)
    if ordinal:
        unit_order = {"部": 0, "卷": 1, "篇": 2}[ordinal.group("unit")]
        return (1, unit_order, int(ordinal.group("number")), first_order, path)
    branch_order = 1 if path[-1].endswith("线") else 0
    return (2, branch_order, 0, first_order, path)


def sort_links(links: list[Link]) -> list[Link]:
    """Put the supplied page first, then order each installment series."""
    base_links = sorted(
        (link for link in links if link.kind == "base"),
        key=lambda link: link.order,
    )
    remaining = [link for link in links if link.kind != "base"]
    parsed = [(link, parse_installment_link(link.text)) for link in remaining]
    structured = [(link, metadata) for link, metadata in parsed if metadata]
    if structured:
        groups: dict[tuple[str, ...], list[tuple[Link, InstallmentMetadata]]] = {}
        for link, metadata in structured:
            groups.setdefault(metadata.series_path, []).append((link, metadata))
        ordered_groups = sorted(
            groups.items(),
            key=series_group_sort_key,
        )
        structured_urls = {link.url for link, _ in structured}
        unstructured = [
            link for link in remaining if link.url not in structured_urls
        ]
        prefatory = sort_unstructured_links(
            [link for link in unstructured if special_chapter_stage(link.text) == 0]
        )
        ordered: list[Link] = [*base_links, *prefatory]
        for _, items in ordered_groups:
            ordered.extend(
                link
                for link, _ in sorted(
                    items,
                    key=lambda item: metadata_sort_key(item[1], item[0].order),
                )
            )
        ordered.extend(
            sort_unstructured_links(
                [
                    link
                    for link in unstructured
                    if special_chapter_stage(link.text) != 0
                ]
            )
        )
        return ordered
    return base_links + sort_unstructured_links(remaining)


def extract_thread_info(html_text: str) -> dict[str, object] | None:
    match = re.search(r"const\s+threadInfo\s*=\s*(\{.*?\});", html_text, re.S)
    if not match:
        return None
    try:
        value = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def forum_work_title(text: str) -> str:
    """Return a normalized title from the first Cool18-style 【book】 wrapper."""
    match = re.search(r"【(?P<title>[^】]{2,160})】", text)
    if not match:
        return ""
    return re.sub(
        r"[^0-9a-z\u3400-\u9fff]+",
        "",
        unicodedata.normalize("NFKC", match.group("title")).lower(),
    )


def forum_work_titles_related(root_subject: str, candidate_subject: str) -> bool:
    """Reject an obviously different wrapped work while allowing named branches."""
    root = forum_work_title(root_subject)
    candidate = forum_work_title(candidate_subject)
    if not root or not candidate:
        return True
    contained = min(len(root), len(candidate)) >= 4 and (
        root in candidate or candidate in root
    )
    if root == candidate or contained:
        return True
    return SequenceMatcher(None, root, candidate).ratio() >= 0.55


def reply_links_from_items(
    thread_info: dict[str, object],
    items: object,
    base_url: str,
    pattern: str | None,
) -> list[Link]:
    """Filter dynamic replies down to likely continuation installments."""
    if not isinstance(items, list):
        return []
    root_tid = str(thread_info.get("tid", ""))
    author_uid = str(thread_info.get("uid", ""))
    author_name = str(thread_info.get("username", "")).strip()
    root_subject = str(thread_info.get("subject", ""))
    custom = re.compile(pattern, re.I) if pattern else None
    links: list[Link] = []
    seen: set[str] = set()
    for order, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        tid = str(item.get("tid", ""))
        subject = re.sub(r"\s+", " ", str(item.get("subject", ""))).strip()
        item_uid = str(item.get("uid", ""))
        item_name = str(item.get("username", "")).strip()
        try:
            content_size = int(item.get("size", 0))
        except (TypeError, ValueError):
            content_size = 0
        same_root = (
            str(item.get("rootid", "")) == root_tid
            or str(item.get("uptid", "")) == root_tid
        )
        same_author = (author_uid and item_uid == author_uid) or (
            author_name and item_name == author_name
        )
        if not tid.isdigit() or tid == root_tid or not same_root or not same_author or content_size < 100:
            continue
        if BAD_LINK_TEXT.fullmatch(subject):
            continue
        absolute = canonical_url(
            urljoin(base_url, f"index.php?app=forum&act=threadview&tid={tid}")
        )
        candidate = f"{subject} {absolute}"
        metadata = parse_installment_link(subject)
        matches = (
            bool(custom.search(candidate))
            if custom
            else bool(
                metadata
                or REPLY_CHAPTER_RE.search(subject)
                or CHAPTER_RANGE_RE.search(subject)
            )
        )
        related_work = custom is not None or forum_work_titles_related(root_subject, subject)
        if not matches or not related_work or absolute in seen:
            continue
        links.append(Link(absolute, subject, order, "reply"))
        seen.add(absolute)
    return sort_links(links)


def discover_reply_links(
    html_text: str,
    base_url: str,
    pattern: str | None,
    timeout: int,
    retries: int,
) -> list[Link]:
    """Load cool18's dynamic reply tree and extract continuation posts."""
    if not is_cool18_url(base_url):
        return []
    thread_info = extract_thread_info(html_text)
    if not thread_info or not str(thread_info.get("tid", "")).isdigit():
        return []
    endpoint = urljoin(
        base_url,
        f"index.php?app=forum&act=achildlist&tid={thread_info['tid']}",
    )
    try:
        reply_data = json.loads(fetch(endpoint, timeout, retries))
    except ManualVerificationRequired:
        raise
    except (RuntimeError, json.JSONDecodeError):
        return []
    return reply_links_from_items(thread_info, reply_data, base_url, pattern)


def forum_reply_header_urls(html_text: str, base_url: str) -> set[str]:
    """Return quoted parent-post URLs from Cool18's non-content reply header."""
    urls: set[str] = set()
    blocks = re.findall(
        r"<(?:span|div)\b[^>]*class=[\"'][^\"']*\breply-info\b[^\"']*[\"']"
        r"[^>]*>.*?</(?:span|div)>",
        html_text,
        re.IGNORECASE | re.DOTALL,
    )
    for block in blocks:
        href = re.search(r"\bhref=[\"'](?P<url>[^\"']+)[\"']", block, re.IGNORECASE)
        if href:
            urls.add(canonical_url(urljoin(base_url, html.unescape(href.group("url")))))
    return urls


def classical_catalog(url: str) -> bool:
    parts = urlsplit(url)
    return parts.hostname in {'www.gushiwen.cn', 'www.guwendao.net', 'www.guwendao.cn'} and bool(
        re.fullmatch(r'/guwen/book_[0-9a-f]+\.aspx', parts.path))


def discover_links(html_text: str, base_url: str, pattern: str | None, external: bool) -> list[Link]:
    parser = PageParser()
    parser.feed(html_text)
    custom = re.compile(pattern, re.I) if pattern else None
    base_host = urlsplit(base_url).netloc.lower()
    classical = not custom and classical_catalog(base_url)
    parts = urlsplit(base_url)
    if (not custom and parts.hostname in {'www.gushiwen.cn', 'www.guwendao.net', 'www.guwendao.cn'}
            and re.fullmatch(r'/guwen/bookv_[0-9a-f]+\.aspx', parts.path)):
        return [Link(base_url, parser.title.split('_')[0], -1, 'base')]
    reply_header_urls = forum_reply_header_urls(html_text, base_url)
    found: list[Link] = []
    seen: set[str] = set()
    for link in parser.links:
        if not link.url or link.url.startswith(("javascript:", "mailto:", "#")):
            continue
        absolute = canonical_url(urljoin(base_url, link.url))
        if not custom and absolute in reply_header_urls:
            continue
        candidate = f"{link.text} {absolute}"
        matches = bool(custom.search(candidate)) if custom else is_chapter_label(link.text)
        if classical:
            matches = re.fullmatch(r'/guwen/bookv_[0-9a-f]+\.aspx', urlsplit(absolute).path)
        if not matches or BAD_LINK_TEXT.fullmatch(link.text.strip()):
            continue
        if not external and not same_site_host(base_url, absolute):
            continue
        if absolute not in seen:
            found.append(Link(absolute, link.text or absolute, link.order))
            seen.add(absolute)
    if classical:
        return found
    # On forum sites the supplied URL may itself contain several early chapters
    # below the link directory. Include it when either its title is chapter-like
    # or its readable body can be split into multiple local chapters.
    canonical_base = canonical_url(base_url)
    local_parts = split_chapters(
        parser.title,
        clean_text(parser.readable_text),
    )
    include_base = is_chapter_label(parser.title) or len(local_parts) >= 2
    if not custom and include_base and canonical_base not in seen:
        # Keep duplicate query parameters, their order and exact escaping for the actual request.
        found.append(Link(base_url, parser.title, -1, "base"))
    return sort_links(found)


def directory_link_conflict_reports(
    html_text: str,
    base_url: str,
) -> list[str]:
    """Expose different declared chapter ranges that share one destination."""
    parser = PageParser()
    parser.feed(html_text)
    labels_by_url: dict[str, list[str]] = {}
    for link in parser.links:
        if not link.url or not is_chapter_label(link.text):
            continue
        absolute = canonical_url(urljoin(base_url, link.url))
        labels_by_url.setdefault(absolute, []).append(
            re.sub(r"\s+", " ", link.text).strip()
        )
    reports: list[str] = []
    for url, labels in labels_by_url.items():
        distinct = list(dict.fromkeys(labels))
        spans = {
            chapter_span(normalized_link_chapter_title(label))
            for label in distinct
        }
        spans.discard(None)
        if len(distinct) < 2 or len(spans) < 2:
            continue
        reports.append(
            "⚠ 目录链接冲突："
            + " / ".join(f"“{label}”" for label in distinct)
            + f" 共同指向 {url}。请核对目标页正文；如有缺章，"
            "在分章方案的“补抓链接”区填入正确网址后重新读取。"
        )
    return reports


def cleanup_reason(line: str, *, terminal: bool = False) -> str:
    if terminal:
        return "论坛页尾或站务区域"
    if re.match(r"^评分完成[：:]", line):
        return "评分或奖励信息"
    if re.match(r"^原创[：:].*?\d{4}[-_/]\d{1,2}[-_/]\d{1,2}.*?首发[：:]", line):
        return "首发平台或转载信息"
    if re.fullmatch(r"[＊*]{8,}", line):
        return "装饰分隔线"
    if ALICESW_INFO_LINE_RE.fullmatch(line):
        return "网页书名、作者、字数和时间信息栏"
    if FORUM_ARTICLE_TITLE_LINE_RE.fullmatch(line):
        return "论坛文章的重复书名栏"
    if FORUM_ARTICLE_METADATA_LINE_RE.fullmatch(line):
        return "论坛文章的作者、发表日期或字数信息"
    if re.search(r"上一[章页]|下一[章页]|返回|导航|目录", line):
        return "网页导航"
    return "站务、广告或网页冗余信息"


def make_cleanup_candidate(text: str, reason: str) -> CleanupCandidate:
    key = hashlib.sha256(f"{reason}\0{text}".encode("utf-8")).hexdigest()[:16]
    return CleanupCandidate(key, text, reason)


def analyze_clean_text(
    text: str,
    *,
    preserve_cleanup_markers: bool,
    deduplicate_adjacent_lines: bool = True,
) -> CleanTextAudit:
    """Clean prose while optionally retaining reversible deletion markers."""
    lines: list[str] = []
    candidates: dict[str, CleanupCandidate] = {}
    last = ""
    source_nonempty_position = 0
    in_opening_metadata = True

    def record_cleanup(value: str, reason: str, *, inline: bool = False) -> None:
        candidate = make_cleanup_candidate(value, reason)
        existing = candidates.get(candidate.key)
        if existing:
            existing.occurrences += 1
        else:
            candidates[candidate.key] = candidate
        if preserve_cleanup_markers:
            suffix = "_inline" if inline else ""
            lines.append(f"{CLEANUP_MARKER_PREFIX}{candidate.key}{suffix}_]]")

    for raw_line in text.splitlines():
        # Keep each timestamp intact until we know where its chapter ends.
        if is_forum_edit(raw_line):
            in_opening_metadata = False
            last = raw_line.strip()
            lines.append(last)
            source_nonempty_position += 1
            continue
        line = html.unescape(re.sub(r"\s+", " ", raw_line)).strip()
        # Many forum posts were authored as fixed-width text. HTML collapses
        # their hard line breaks into visible spaces inside Chinese sentences.
        # Remove only spaces between CJK text/punctuation; keep English spacing.
        line = re.sub(
            r"(?<=[\u3400-\u9fff，。！？；：、“”‘’（）《》〈〉…—]) "
            r"(?=[\u3400-\u9fff，。！？；：、“”‘’（）《》〈〉…—])",
            "",
            line,
        )
        if not line:
            continue
        source_nonempty_position += 1
        if deduplicate_adjacent_lines and line == last:
            record_cleanup(html.unescape(raw_line).strip(), "相邻重复行")
            continue
        # Cool18 repeats upload metadata before the story. Restrict these
        # deliberately narrow rules to the opening metadata block so a
        # similarly worded line in the novel remains untouched. Every removal
        # stays in the reviewable cleanup list and can be changed to “保留”.
        if in_opening_metadata and source_nonempty_position <= 16 and (
            FORUM_ARTICLE_TITLE_LINE_RE.fullmatch(line)
            or FORUM_ARTICLE_METADATA_LINE_RE.fullmatch(line)
        ):
            record_cleanup(html.unescape(raw_line).strip(), cleanup_reason(line))
            last = line
            continue
        if AUTHOR_NOTE_RE.match(line):
            in_opening_metadata = False
            lines.append(AUTHOR_NOTE_RAW_PREFIX + line)
            last = line
            continue
        # Forum footers start at a stable marker. Keep any prose before a marker
        # that happens to share the same HTML line, then discard the entire tail.
        terminal = TERMINAL_NOISE_RE.search(line)
        if terminal:
            prefix = line[:terminal.start()].strip()
            if prefix and (not deduplicate_adjacent_lines or prefix != last):
                lines.append(prefix)
            removed = line[terminal.start():].strip()
            if removed:
                original = html.unescape(raw_line).strip()
                boundary = TERMINAL_NOISE_RE.search(original)
                if boundary:
                    start = boundary.start()
                    if prefix:
                        start = len(original[:start].rstrip())
                    removed = original[start:]
                # A paragraph can end with several independent footer controls. Keep
                # the space preceding each control with that fragment for restoration.
                reason = cleanup_reason(removed, terminal=True)
                if prefix:
                    start = 0
                    for match in TERMINAL_NOISE_RE.finditer(removed):
                        fragment = removed[start:match.start()].rstrip()
                        if fragment:
                            record_cleanup(fragment, reason, inline=True)
                            start += len(fragment)
                    removed = removed[start:]
                record_cleanup(removed, reason, inline=bool(prefix))
            break
        # Exclude obvious page chrome while retaining ordinary novel prose.
        if DROP_LINE_RE.fullmatch(line) or ALICESW_INFO_LINE_RE.fullmatch(line):
            record_cleanup(html.unescape(raw_line).strip(), cleanup_reason(line))
            continue
        in_opening_metadata = False
        lines.append(line)
        last = line
    cleaned = "\n\n".join(reflow_broken_lines(lines)).strip()
    return CleanTextAudit(cleaned, tuple(candidates.values()))


def clean_text(text: str, *, deduplicate_adjacent_lines: bool = True) -> str:
    return analyze_clean_text(
        text,
        preserve_cleanup_markers=False,
        deduplicate_adjacent_lines=deduplicate_adjacent_lines,
    ).text


def clean_book_title(raw_title: str) -> str:
    """Prefer the actual work name over a forum upload-range title."""
    wrapped = re.search(r"【(?P<title>[^】]{2,160})】", raw_title)
    if wrapped:
        return re.sub(r"\s+", " ", wrapped.group("title")).strip()
    title = re.sub(r"\s+", " ", raw_title).strip()
    title = re.sub(r"\s+(?:作者|原作)\s*[：:].*$", "", title).strip()
    return title or "未命名小说"


def clean_site_metadata_label(text: str) -> str:
    """Remove icon-font glyphs and HTML decoration from a metadata label."""
    value = re.sub(r"<[^>]+>", " ", html.unescape(text))
    value = re.sub(r"[\ue000-\uf8ff]", " ", value)
    return re.sub(r"\s+", " ", value).strip(" ：:|｜")


def extract_alicesw_metadata(
    html_text: str,
    source_url: str,
) -> tuple[str, str]:
    """Read the work title and author from AliceSW's catalog/info bars."""
    hostname = (urlsplit(source_url).hostname or "").lower().removeprefix("www.")
    if hostname not in {"alicesw.com", "alicesw.tw"}:
        return "", ""

    parser = PageParser()
    parser.feed(html_text)
    book_title = ""
    author = ""
    for link in parser.links:
        absolute = urljoin(source_url, link.url)
        path = urlsplit(absolute).path
        label = clean_site_metadata_label(link.text)
        if not book_title and re.fullmatch(r"/novel/\d+\.html", path) and label:
            if label not in {"返回书页", "章节目录"}:
                book_title = label
        query = dict(parse_qsl(urlsplit(absolute).query, keep_blank_values=True))
        if not author and query.get("f", "").lower() == "author":
            author = clean_site_metadata_label(query.get("q", "") or label)

    # The catalog page uses `/search/作者.html` instead of a query string.
    if not author:
        match = re.search(
            r"作者\s*[：:]\s*<a\b[^>]*>(?P<author>.*?)</a>",
            html_text,
            re.IGNORECASE | re.DOTALL,
        )
        if match:
            author = clean_site_metadata_label(match.group("author"))
    return book_title, author


def preferred_book_title(raw_title: str, raw_text: str) -> str:
    """Repair a truncated forum subject from a closely matching body title."""
    title = clean_book_title(raw_title)
    opening_lines = [line.strip() for line in raw_text.splitlines() if line.strip()][:20]
    opening = "\n".join(opening_lines)
    candidates = re.findall(r"【(?P<title>[^】]{2,160})】", opening)
    for line in opening_lines:
        labeled = re.match(r"^(?:书名|作品|标题)\s*[：:]\s*(?P<title>.{2,160})$", line)
        if labeled:
            candidates.append(labeled.group("title"))
    truncated = title.rstrip().endswith(("…", "...")) or bool(
        re.search(r"【[^】]*(?:…|\.\.\.)\s*】", raw_title)
    )
    if not candidates and truncated and opening_lines:
        plain = re.sub(
            r"\s*[（(][^）)]{1,40}[）)]\s*(?:作者|原作)?.*$",
            "",
            opening_lines[0],
        ).strip()
        if plain:
            candidates.append(plain)
    title_key = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", title.lower())
    for candidate in candidates:
        candidate = re.sub(r"\s+", " ", candidate).strip()
        candidate_key = re.sub(
            r"[^0-9a-z\u3400-\u9fff]+", "", candidate.lower()
        )
        prefix_match = (
            truncated
            and len(title_key) >= 4
            and candidate_key.startswith(title_key)
        )
        if len(candidate_key) > len(title_key) and (
            prefix_match
            or SequenceMatcher(None, title_key, candidate_key).ratio() >= 0.80
        ):
            title = candidate
            title_key = candidate_key
    return title


def extract_book_author(raw_title: str, raw_text: str) -> str:
    """Read an explicitly credited author without using the forum account."""
    candidates = [raw_title, *raw_text.splitlines()[:40]]
    for candidate in candidates:
        match = re.search(
            r"(?:作\s*者|原作)\s*[：:]\s*(?P<author>[^\n【】]{1,100})",
            candidate,
            re.IGNORECASE,
        )
        if not match:
            continue
        author = re.split(
            r"\s*(?:首发|发表于|发布于|更新于|字数\s*[：:]|标签\s*[：:]|日期\s*[：:]|时间\s*[：:]|第\s*[0-9一二三四五六七八九十]+章)\b",
            match.group("author"),
            maxsplit=1,
        )[0]
        author = author.strip(" ：:，,。；;")
        for opening, closing in (("（", "）"), ("(", ")"), ("[", "]"), ("【", "】")):
            if author.startswith(opening) and author.endswith(closing):
                author = author[1:-1].strip()
                break
        if author:
            return re.sub(r"\s+", " ", author)
    return ""


def extract_book_description(cleaned_text: str) -> str:
    """Extract only an explicit 简介 block; never synthesize a synopsis."""
    lines = cleaned_text.splitlines()
    heading_re = re.compile(
        r"^\s*(?:【\s*)?(?:内容|作品)?简介(?:\s*】)?\s*[：:]?\s*(?P<inline>.*)$"
    )
    embedded_heading_re = re.compile(
        r"(?:内容|作品)?简介\s*[：:]\s*(?P<inline>.*)$"
    )
    start = -1
    collected: list[str] = []
    for index, line in enumerate(lines[:40]):
        stripped = line.strip()
        match = heading_re.fullmatch(stripped)
        if not match:
            # Some forum preambles append `简介：` to a word-count/tag line.
            # Limit this relaxed search to the opening metadata area so prose
            # mentioning the word 简介 cannot become book metadata.
            match = embedded_heading_re.search(stripped)
        if match:
            start = index + 1
            inline = match.group("inline").strip()
            if inline:
                collected.append(inline)
            break
    if start < 0:
        return ""
    for line in lines[start:]:
        stripped = line.strip()
        if not stripped:
            if collected and collected[-1] != "":
                collected.append("")
            continue
        if (
            CHAPTER_HEADING_RE.fullmatch(stripped)
            or VOLUME_HASH_HEADING_RE.fullmatch(stripped)
            or SPECIAL_CHAPTER_RE.fullmatch(stripped)
            or re.match(r"^(?:作者|原作)\s*[：:]", stripped)
            or (stripped.startswith("【") and is_chapter_label(stripped))
        ):
            break
        collected.append(stripped)
        if sum(len(item) for item in collected) >= 3000:
            break
    while collected and not collected[-1]:
        collected.pop()
    description = "\n".join(collected).strip()
    return description[:3000]


def extract_book_metadata(
    raw_title: str,
    cleaned_text: str,
    source_url: str,
    title_override: str | None = None,
    html_text: str = "",
    raw_text: str = "",
) -> BookMetadata:
    site_title, site_author = extract_alicesw_metadata(html_text, source_url)
    if classical_catalog(source_url):
        author = re.search(r'<div class="book-tag">\s*<span>([^<>]{1,100})</span>', html_text)
        if author:
            site_author = html.unescape(author[1]).strip()
    metadata_source = raw_text or cleaned_text
    resolved_title = re.sub(
        r"\s+",
        " ",
        title_override.strip()
        if title_override
        else site_title or preferred_book_title(raw_title, metadata_source),
    ).strip()
    return BookMetadata(
        title=resolved_title,
        author=site_author or extract_book_author(raw_title, metadata_source),
        description=extract_book_description(cleaned_text),
        source_url=safe_external_url(source_url) or source_url.strip(),
        status=infer_completion_status(raw_title or resolved_title, metadata_source),
    )


def special_heading_title(line: str) -> str | None:
    """Return a clean title for 番外/彩蛋/序章/后记-style headings."""
    matches = list(SPECIAL_HEADING_IN_LINE_RE.finditer(line))
    if not matches:
        return None
    match = matches[-1]
    prefix = line[:match.start()].strip()
    # Permit a bare heading, a book-title wrapper, or a related-link list
    # immediately before the special heading.
    if prefix and not re.search(r"[】）\]\)]\s*$", prefix):
        return None
    return match.group("title").strip()


def special_display_title(text: str) -> str:
    raw = re.sub(r"\s+", " ", text).strip()
    if IF_ROUTE_RE.search(unicodedata.normalize("NFKC", raw)):
        metadata = parse_installment_link(raw)
        return metadata.fallback_title if metadata else "IF线"
    installment = FORUM_INSTALLMENT_RE.match(raw)
    if installment and SPECIAL_CHAPTER_RE.search(installment.group("token")):
        candidate = installment.group("token")
    else:
        candidate = re.sub(r"^\s*【[^】]{1,160}】\s*", "", raw)
    match = SPECIAL_CHAPTER_RE.search(candidate)
    if not match:
        return "番外篇"
    title = candidate[match.start():]
    title = re.sub(
        r"[）)]?\s*(?:作者|原作)\s*[：:].*$",
        "",
        title,
    ).strip(" ：:·—-（）()【】[]")
    title = re.sub(
        r"[（(]\s*(?P<number>[0-9０-９一二三四五六七八九十百千两〇零]+)\s*[）)]",
        lambda found: f"（{number_token_value(normalize_digits(found.group('number')))}）",
        title,
    )
    if title in {"番外", "番外篇"}:
        return "番外篇"
    return re.sub(r"\s+", " ", title)


def is_special_installment(text: str) -> bool:
    """Distinguish a special upload from `番外` that is merely in the book name."""
    if IF_ROUTE_RE.search(unicodedata.normalize("NFKC", text)):
        return True
    match = FORUM_INSTALLMENT_RE.match(text.strip())
    if not match:
        return bool(SPECIAL_CHAPTER_RE.search(text))
    work = match.group("work")
    token = unicodedata.normalize("NFKC", match.group("token")).strip()
    suffix = match.group("suffix")
    metadata = parse_installment_link(text)
    if (
        metadata
        and metadata.numeric_start is not None
        and any(SPECIAL_CHAPTER_RE.search(label) for label in metadata.series_path)
    ):
        return False
    return bool(
        SPECIAL_CHAPTER_RE.search(token)
        or SPECIAL_CHAPTER_RE.search(suffix)
        or (SPECIAL_CHAPTER_RE.search(work) and not INSTALLMENT_NUMBER_RE.fullmatch(token))
    )


def is_special_chapter_title(text: str) -> bool:
    """Count ordinary specials and IF routes in the same content category."""
    normalized = unicodedata.normalize("NFKC", text)
    return bool(SPECIAL_CHAPTER_RE.search(normalized) or IF_ROUTE_RE.search(normalized))


def normalize_digits(text: str) -> str:
    return text.translate(str.maketrans("０１２３４５６７８９", "0123456789"))


def normalize_ordinal_numbers(text: str) -> str:
    """Use half-width Arabic numbers in 第N部/章/回/话/节 headings."""
    def replace(match: re.Match[str]) -> str:
        raw_number = normalize_digits(match.group("number"))
        tokens = re.split(r"\s*[-－—~～至到]\s*", raw_number, maxsplit=1)
        values = [str(number_token_value(token)) for token in tokens]
        number = "-".join(values)
        unit = "章" if match.group("unit") == "集" else match.group("unit")
        return f"第{number}{unit}"

    return TOC_ORDINAL_RE.sub(replace, normalize_digits(text))


def normalize_chapter_title_spacing(text: str) -> str:
    """Put one space between a leaf ordinal and its actual chapter name."""
    normalized = normalize_ordinal_numbers(text)
    normalized = re.sub(
        r"(第\d+(?:-\d+)?(?:章|回|话|节))\s*[`｀·•]\s*(?=\S)",
        r"\1 ",
        normalized,
    )
    normalized = re.sub(
        r"(第\d+(?:-\d+)?(?:章|回|话|节))"
        r"(?:\s*[：:、]\s*|\s*)"
        r"(?=(?![·>→|｜])\S)",
        r"\1 ",
        normalized,
    )
    # A source sometimes prints an ordinal followed only by punctuation, such
    # as `第189章 、`. It is an untitled chapter, not a one-character title.
    return re.sub(
        r"(第\d+(?:-\d+)?(?:章|回|话|节))"
        r"\s*[、，,。．.：:;；·…—-]+\s*$",
        r"\1",
        normalized,
    )


def normalize_part_label(text: str) -> str | None:
    match = re.search(
        r"第\s*([0-9０-９一二三四五六七八九十百千两〇零]+)\s*部",
        text,
    )
    if not match:
        return None
    number = re.sub(r"\s+", "", match.group(1))
    number = normalize_digits(number)
    return f"第{number}部"


def installment_number_path(token: str) -> tuple[int, ...]:
    return tuple(int(piece) for piece in token.split("."))


def installment_phase_order(phase: str, variant: str = "") -> int:
    base = {
        "": -2,
        "前": -1,
        "上": 0,
        "中": 100,
        "下": 200,
        "后": 300,
        "改": 350,
        "修": 350,
        "续": 400,
    }.get(phase[-1:] if phase else "", 500)
    if variant:
        base += ord(variant.lower()) - ord("a") + 1
    return base


def clean_installment_suffix(text: str) -> str:
    """Keep a real subtitle but remove uploader metadata from a link label."""
    cleaned = re.sub(
        r"\s*(?:作\s*者|原\s*作|文|by)\s*[：:].*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return cleaned.strip(" ：:·—-")


def normalize_branch_label(text: str) -> str:
    """Normalize labels such as `be线` without changing Chinese names."""
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).strip()
    return re.sub(r"[a-z]+", lambda match: match.group(0).upper(), compact)


def normalize_special_series_label(text: str, subtitle: str = "") -> str:
    """Normalize `番外一` collection labels while retaining a useful subtitle."""
    match = re.search(
        r"番外(?:篇)?\s*(?P<number>"
        r"[0-9０-９一二三四五六七八九十百千两〇零]+)",
        text,
    )
    if not match:
        return re.sub(r"\s+", " ", text).strip()
    number = number_token_value(normalize_digits(match.group("number")))
    clean_subtitle = subtitle.strip(" ：:·—-")
    return f"番外{number}" + (f" {clean_subtitle}" if clean_subtitle else "")


def parse_installment_link(text: str) -> InstallmentMetadata | None:
    """Parse Cool18-style `【书名】系列（分段）标题` directory links."""
    candidate = text.strip()
    # Some old forum directory anchors omit the final parenthesis, for example
    # `【书名续写】（33-34`. Repair only a numeric installment token at line end;
    # ordinary prose containing an unmatched parenthesis must not become a link.
    unclosed = re.search(r"[（(]\s*(?P<token>[^）)]{1,60})\s*$", candidate)
    if unclosed:
        token = unicodedata.normalize("NFKC", unclosed.group("token")).strip()
        if INSTALLMENT_NUMBER_RE.fullmatch(token):
            candidate += "）"
    match = FORUM_INSTALLMENT_RE.match(candidate)
    if not match:
        return None
    work = re.sub(r"\s+", " ", match.group("work")).strip()
    series = re.sub(r"\s+", " ", match.group("series")).strip(" ：:·—-")
    token = unicodedata.normalize("NFKC", match.group("token")).strip()
    suffix = clean_installment_suffix(
        re.sub(r"\s+", " ", match.group("suffix")).strip()
    )

    series_path: list[str] = []
    if series:
        ordinal_part = normalize_part_label(series)
        if ordinal_part and re.search(r"第?\s*[一二三四五六七八九十百千两〇零0-9０-９]+\s*部", series):
            series_path.append(normalize_ordinal_numbers(ordinal_part))
        else:
            plain_part = re.fullmatch(
                r"[0-9０-９一二三四五六七八九十两〇零]+",
                series,
            )
            part_number = (
                number_token_value(normalize_digits(series))
                if plain_part
                else 0
            )
            if 1 <= part_number <= 20:
                # Old Cool18 directories often abbreviate `第1部` to the bare
                # digit between the book wrapper and the chapter range:
                # `【书名】１（０８-１２）`.
                series_path.append(f"第{part_number}部")
            else:
                named = re.match(r"^(?P<section>\S{1,20}?篇)\s+(?P<work>\S.+)$", series)
                if named:
                    series_path.extend((named.group("section"), named.group("work")))
                else:
                    series_path.append(series)
    if not series_path and re.search(r"(?:续写|续篇)$", work):
        series_path.append("续写")

    # IF routes are side-story branches, not peer editions of the main work.
    # Cool18 commonly publishes them as three directory links named IF线上/中/下.
    # IF线 and ordinary 番外 are peer TOC branches even though both are
    # classified as supplementary content.
    if_route = IF_ROUTE_TOKEN_RE.fullmatch(token)
    if if_route:
        series_path = [
            label for label in series_path if label not in {"番外", "番外篇"}
        ]
        if not series_path or series_path[-1] != "IF线":
            series_path.append("IF线")
        phase = if_route.group("phase") or ""
        number = if_route.group("number") or ""
        if phase:
            leaf = f"{phase}篇"
            phase_order = {"上": 0, "中": 100, "下": 200}[phase]
            sort_start = sort_end = (10**8,)
            numeric_start = numeric_end = None
        elif number:
            value = int(number)
            leaf = f"第{value}章"
            phase_order = -2
            sort_start = sort_end = (value,)
            numeric_start = numeric_end = value
        else:
            leaf = "正文"
            phase_order = -2
            sort_start = sort_end = (10**8,)
            numeric_start = numeric_end = None
        return InstallmentMetadata(
            tuple(series_path),
            (leaf,),
            numeric_start,
            numeric_end,
            leaf,
            sort_start,
            sort_end,
            phase_order,
            -1,
            False,
        )

    # A common directory spelling puts the supplementary collection and its
    # numeric range in the same parenthesized token: `（番外篇 20-21）` or
    # `（彩蛋 1-6）`.
    # Without separating that prefix, these links keep the forum's newest-first
    # DOM order and the EPUB TOC is reversed. Parse them as an explicit peer
    # branch whose children use the actual numeric range for chronological sorting.
    inline_special = INLINE_SPECIAL_RANGE_TOKEN_RE.fullmatch(token)
    if inline_special:
        token = inline_special.group("token").strip()
        collection = (
            "彩蛋"
            if inline_special.group("series").startswith("彩蛋")
            else "番外"
        )
        if not series_path or series_path[-1] != collection:
            series_path.append(collection)

    special_series = SPECIAL_SERIES_TOKEN_RE.fullmatch(token)
    if special_series:
        collection = normalize_special_series_label(
            special_series.group("series"),
            special_series.group("title") or "",
        )
        token = special_series.group("token").strip()
        if not series_path or series_path[-1] != collection:
            series_path.append(collection)

    # Some Cool18 uploaders put the collection inside the parentheses, for
    # example `（第一卷 3-4）`, instead of between 【书名】 and the parentheses.
    # Separate that structural prefix before parsing the actual chapter range.
    ordinal_token = ORDINAL_SERIES_TOKEN_RE.fullmatch(token)
    if ordinal_token:
        collection = normalize_ordinal_numbers(ordinal_token.group("series"))
        token = ordinal_token.group("token").strip()
        if not series_path or series_path[-1] != collection:
            series_path.append(collection)

    # Some directories put a parallel edition/ending branch inside the same
    # parentheses as the installment number, e.g. `（重制版 28完）` or
    # `（be线 2）`. Treat the prefix as a TOC parent and parse the remainder as
    # the actual installment number.
    branch_token = INSTALLMENT_BRANCH_TOKEN_RE.fullmatch(token)
    if branch_token:
        branch = normalize_branch_label(branch_token.group("branch"))
        token = branch_token.group("number").strip()
        if not series_path or series_path[-1] != branch:
            series_path.append(branch)

    numeric_start: int | None = None
    numeric_end: int | None = None
    sort_start: tuple[int, ...] | None = None
    sort_end: tuple[int, ...] | None = None
    phase_order = -2
    subpart = -1
    navigation_only = False
    leaf_path: list[str] = []
    numeric = INSTALLMENT_NUMBER_RE.fullmatch(token)
    if numeric:
        start_token = numeric.group("start")
        end_token = numeric.group("end") or start_token
        sort_start = installment_number_path(start_token)
        sort_end = installment_number_path(end_token)
        start_phase = numeric.group("start_phase") or ""
        end_phase = numeric.group("end_phase") or ""
        start_variant = (numeric.group("start_variant") or "").lower()
        end_variant = (numeric.group("end_variant") or "").lower()
        start_part = numeric.group("start_part")
        end_part = numeric.group("end_part")
        phase_order = installment_phase_order(start_phase, start_variant)
        subpart = int(start_part) if start_part else -1
        finish = numeric.group("finish") or ""
        dotted = len(sort_start) > 1 or len(sort_end) > 1
        navigation_only = bool(dotted or start_part or end_part)
        if not dotted:
            numeric_start = sort_start[0]
            numeric_end = sort_end[0]

        if navigation_only:
            start_label = start_token
            if start_phase or start_variant:
                start_label += f"（{start_phase}{start_variant}）"
            if start_part:
                start_label += f" part.{int(start_part)}"
            if end_token != start_token or end_phase or end_variant or end_part:
                end_label = end_token
                if end_phase or end_variant:
                    end_label += f"（{end_phase}{end_variant}）"
                if end_part:
                    end_label += f" part.{int(end_part)}"
                start_label = f"{start_label}-{end_label}"
            leaf_path.append(f"分段 {start_label}")
        elif numeric_end != numeric_start:
            if start_phase or end_phase:
                start_label = f"第{numeric_start}章" + (
                    f"（{start_phase}{start_variant}）"
                    if start_phase or start_variant
                    else ""
                )
                end_label = f"第{numeric_end}章" + (
                    f"（{end_phase}{end_variant}）"
                    if end_phase or end_variant
                    else ""
                )
                leaf_path.append(f"{start_label}-{end_label}")
            else:
                leaf_path.append(f"第{numeric_start}-{numeric_end}章")
        else:
            leaf_path.append(f"第{numeric_start}章")
            phase = f"{start_phase}{start_variant}"
            if phase:
                leaf_path.append(phase)
            elif finish:
                # `完` marks publication status, not a child chapter. Keep it
                # inline only as a fallback when the body has no real heading.
                leaf_path[-1] += "（完）"
    elif CHINESE_INSTALLMENT_RE.fullmatch(token):
        numeric_start = numeric_end = number_token_value(token)
        sort_start = sort_end = (numeric_start,)
        leaf_path.append(f"第{numeric_start}章")
    elif token == "序":
        leaf_path.append("序章")
    else:
        leaf_path.append(token)

    numeric_token = sort_start is not None
    named_series = bool(series and re.search(r"(?:第?.+部|篇|版|卷)", series))
    special_token = bool(re.search(r"(?:序|后日谈|幻想篇|番外|终章|尾声|后记)", token))
    if not (numeric_token or named_series or special_token):
        return None

    if suffix and numeric_start is not None and len(leaf_path) == 1:
        leaf_path[-1] = f"{leaf_path[-1]} {suffix}"
    fallback_title = " · ".join(leaf_path)
    return InstallmentMetadata(
        tuple(series_path),
        tuple(leaf_path),
        numeric_start,
        numeric_end,
        fallback_title,
        sort_start,
        sort_end,
        phase_order,
        subpart,
        navigation_only,
    )


def normalized_link_chapter_title(text: str) -> str:
    installment = parse_installment_link(text)
    if installment:
        return installment.fallback_title
    range_match = CHAPTER_RANGE_RE.search(text)
    if range_match:
        start = normalize_digits(range_match.group(1))
        range_text = range_match.group(0)
        end_match = re.search(
            r"[-－—~～至到]\s*([0-9０-９]{1,4})",
            range_text,
        )
        if end_match:
            return f"第{start}-{normalize_digits(end_match.group(1))}章"
    stripped = re.sub(
        r"^\s*【[^】]{1,160}】\s*(?=第\s*[0-9０-９一二三四五六七八九十百千两〇零]+\s*(?:章|回|话|节|集)\b)",
        "",
        text,
    ).strip()
    if stripped != text:
        return stripped
    single_match = CHAPTER_SINGLE_RE.search(text)
    if single_match:
        return f"第{normalize_digits(single_match.group(1))}章"
    return text


def align_installment_chapters(
    metadata: InstallmentMetadata | None,
    parts: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Use a directory segment label when one page cannot express it itself."""
    normalized = [
        (normalize_ordinal_numbers(title), body)
        for title, body in parts
    ]
    if not metadata:
        return normalized
    if metadata.navigation_only:
        return normalized
    use_page_segment = bool(
        len(metadata.leaf_path) >= 2
        or (metadata.series_path and metadata.numeric_start is None)
        or "）-第" in metadata.fallback_title
    )
    if use_page_segment:
        body_lines: list[str] = []
        parent_heading = metadata.leaf_path[0] if metadata.leaf_path else ""
        for part_title, part_body in normalized:
            same_parent = re.sub(r"\s+", "", part_title) == re.sub(
                r"\s+", "", parent_heading
            )
            generic_special = part_title in {"番外", "番外篇"}
            if len(normalized) > 1 and not same_parent and not generic_special:
                body_lines.append(SUBHEADING_PREFIX + part_title)
            body_lines.extend(
                line for line in part_body.splitlines() if line.strip()
            )
        return [(metadata.fallback_title, "\n".join(body_lines))]
    if len(normalized) != 1:
        return normalized
    title, body = normalized[0]
    fallback = metadata.fallback_title
    # 上/中/下 pages under one chapter and named side-story installments are
    # distinct navigation leaves even when their bodies repeat a generic H1.
    if metadata.numeric_start is None:
        return [(fallback, body)]
    if chapter_span(title) is None:
        return [(fallback, body)]
    return normalized


def is_ordinal_part_label(label: str | None) -> bool:
    if not label:
        return False
    return bool(
        re.fullmatch(
            r"第[0-9]+部(?:\s+\S.*)?",
            normalize_ordinal_numbers(label),
        )
    )


def assign_original_continuation_parts(pages: list[DownloadedPage]) -> bool:
    """Promote an obvious original/continuation collection to two book parts."""
    named_labels = {
        re.sub(r"\s+", "", page.part_label)
        for page in pages
        if page.part_label
    }
    has_unlabelled_original = any(not page.part_label for page in pages)
    if (
        not has_unlabelled_original
        or not named_labels
        or not all(CONTINUATION_PART_RE.fullmatch(label) for label in named_labels)
    ):
        return False
    for page in pages:
        page.part_label = "第2部 续作" if page.part_label else "第1部 原作"
    return True


def assign_parallel_version_parts(pages: list[DownloadedPage]) -> bool:
    """Give unlabelled pages a peer branch beside explicit editions/endings."""
    named_labels = {
        re.sub(r"\s+", "", page.part_label)
        for page in pages
        if page.part_label
    }
    has_unlabelled = any(not page.part_label for page in pages)
    if (
        not has_unlabelled
        or not named_labels
        or any(IF_ROUTE_RE.search(label) for label in named_labels)
        or not all(PARALLEL_VERSION_PART_RE.fullmatch(label) for label in named_labels)
    ):
        return False
    for page in pages:
        if not page.part_label:
            page.part_label = "原版"
    return True


def assign_supplementary_collection_parts(pages: list[DownloadedPage]) -> bool:
    """Separate a main work from explicitly named specials and related works."""
    ordinary = [page for page in pages if not page.supplementary_collection]
    supplements = [page for page in pages if page.supplementary_collection]
    if (
        not ordinary
        or not supplements
        or any(page.part_label for page in ordinary)
        or any(not page.part_label for page in supplements)
    ):
        return False
    labels = {page.part_label or "" for page in supplements}

    def label_key(label: str) -> tuple[int, int, str]:
        special = re.match(r"^番外(?P<number>[0-9]+)(?:\s|$)", label)
        if special:
            return (0, int(special.group("number")), label)
        return (1, 0, label)

    ordered_labels = sorted(labels, key=label_key)
    mapping = {
        label: f"第{index}部 {label}"
        for index, label in enumerate(ordered_labels, 2)
    }
    for page in ordinary:
        page.part_label = "第1部 正篇"
    for page in supplements:
        page.part_label = mapping[page.part_label or ""]
    return True


def story_group_number(link_text: str) -> int | None:
    metadata = parse_installment_link(link_text)
    if not metadata or not metadata.sort_start:
        return None
    return metadata.sort_start[0]


def story_label_number(label: str | None) -> int | None:
    if not label:
        return None
    match = STORY_HEADING_RE.fullmatch(label)
    if not match:
        return None
    return number_token_value(normalize_digits(match.group("number")))


def assign_story_collection_parts(pages: list[DownloadedPage]) -> int:
    """Carry a 第N篇 title to every upload page in the same numeric group."""
    labels: dict[int, str] = {}
    for page in pages:
        number = story_label_number(page.part_label)
        if number is not None:
            labels[number] = page.part_label or f"第{number}篇"
    assigned = 0
    for page in pages:
        group = story_group_number(page.link_text)
        if page.part_label or group not in labels:
            continue
        page.part_label = labels[group]
        assigned += 1
    return assigned


def upload_phase_label(link_text: str) -> str | None:
    candidate = FORUM_INSTALLMENT_RE.match(link_text.strip())
    if not candidate:
        return None
    token = unicodedata.normalize("NFKC", candidate.group("token")).strip()
    match = re.match(r"^[0-9]+(?:\.[0-9]+)*(?P<phase>[上中下])", token)
    return f"{match.group('phase')}篇" if match else None


def normalize_story_phase_pages(pages: list[DownloadedPage]) -> int:
    """Turn upload labels like `3中` / `4上 part.2` into story leaves."""
    changed = 0
    for page in pages:
        phase = upload_phase_label(page.link_text)
        group = story_group_number(page.link_text)
        if (
            not phase
            or group is None
            or story_label_number(page.part_label) != group
        ):
            continue
        ordinary = [
            (title, body)
            for title, body in page.chapters
            if not SPECIAL_CHAPTER_RE.search(title)
        ]
        special = [
            (title, body)
            for title, body in page.chapters
            if SPECIAL_CHAPTER_RE.search(title)
        ]
        if len(ordinary) != 1:
            continue
        page.chapters = [(phase, ordinary[0][1]), *special]
        changed += 1
    return changed


def inherit_story_subsections(pages: list[DownloadedPage]) -> int:
    """Continue a named 中部/下部 parent across an upload page boundary."""
    current: dict[str, str] = {}
    changed = 0
    for page in pages:
        story = page.part_label
        if story_label_number(story) is None:
            continue
        revised: list[tuple[str, str]] = []
        for title, body in page.chapters:
            path = explicit_hierarchy_path(title) or toc_path(title)
            if (
                len(path) >= 2
                and re.match(r"^(?:上部|中部|下部|上篇|中篇|下篇)\b", path[0])
            ):
                current[story] = path[0]
            elif len(path) == 1 and chapter_span(path[0]) and story in current:
                title = f"{current[story]} · {title}"
                changed += 1
            revised.append((title, body))
        page.chapters = revised
    return changed


def normalize_markdown_body_markup(pages: list[DownloadedPage]) -> int:
    """Convert useful Markdown headings and drop repeated/end markers in prose."""
    changed = 0
    for page in pages:
        revised: list[tuple[str, str]] = []
        for title, body in page.chapters:
            output: list[str] = []
            for line in body.splitlines():
                markdown = MARKDOWN_HEADING_RE.fullmatch(line.strip())
                if not markdown:
                    output.append(line)
                    continue
                heading = markdown.group("title").strip()
                compact = re.sub(r"\s+", "", heading)
                parent_compact = re.sub(r"\s+", "", page.part_label or "")
                title_compact = re.sub(r"\s+", "", title)
                completion = bool(
                    re.fullmatch(
                        r"(?:(?:上|中|下)(?:部|篇)?|全文)?完(?:待续)?",
                        compact,
                    )
                )
                redundant = bool(
                    heading
                    and (
                        compact == title_compact
                        or compact == parent_compact
                        or (
                            title_compact
                            and title_compact in compact
                            and parent_compact
                            and re.sub(r"^第[0-9]+篇", "", parent_compact) in compact
                        )
                    )
                )
                if completion or redundant:
                    changed += 1
                    continue
                output.append(SUBHEADING_PREFIX + heading)
                changed += 1
            revised.append((title, "\n".join(output).strip()))
        page.chapters = revised
    return changed


def reconcile_continuous_unbranched_link_numbers(
    pages: list[DownloadedPage],
) -> int:
    """Trust a validated plain-link sequence over isolated body misnumbering.

    A forum author may paste an old/revised heading into one ordinary numbered
    post.  Three or more consecutive, explicitly unbranched link numbers are a
    stronger signal for that collection.  Named links such as `BE线 27` are
    deliberately excluded, so their body heading can still correct the link.
    """
    candidates: list[tuple[DownloadedPage, int]] = []
    for page in pages:
        metadata = parse_installment_link(page.link_text)
        if (
            not metadata
            or metadata.series_path
            or metadata.navigation_only
            or metadata.numeric_start is None
            or metadata.numeric_start != metadata.numeric_end
        ):
            continue
        candidates.append((page, metadata.numeric_start))
    numbers = sorted({number for _, number in candidates})
    if len(numbers) < 3 or numbers != list(range(numbers[0], numbers[-1] + 1)):
        return 0

    corrected = 0
    for page, link_number in candidates:
        if len(page.chapters) != 1:
            continue
        title, body = page.chapters[0]
        path = explicit_hierarchy_path(title) or toc_path(title)
        leaf = path[-1] if path else title
        matches = list(TOC_ORDINAL_RE.finditer(leaf))
        if not matches:
            continue
        match = matches[-1]
        body_number = number_token_value(
            normalize_digits(match.group("number")).split("-")[0]
        )
        if body_number == link_number:
            continue
        suffix = leaf[match.end():]
        page.chapters = [
            (f"第{link_number}{match.group('unit')}{suffix}", body)
        ]
        if page.part_label and PARALLEL_VERSION_PART_RE.fullmatch(page.part_label):
            page.part_label = None
        corrected += 1
    return corrected


def has_hierarchy_prefix(title: str, prefix: str) -> bool:
    normalized_title = re.sub(r"\s+", "", normalize_ordinal_numbers(title))
    normalized_prefix = re.sub(r"\s+", "", normalize_ordinal_numbers(prefix))
    return normalized_title == normalized_prefix or normalized_title.startswith(
        normalized_prefix + "·"
    )


def chapter_span(title: str) -> tuple[int, int] | None:
    matches = [
        match
        for match in TOC_ORDINAL_RE.finditer(title)
        if match.group("unit") in {"章", "话", "回", "节", "集"}
    ]
    if not matches:
        return None
    match = matches[-1]
    number_text = normalize_digits(match.group("number"))
    tokens = re.split(r"\s*[-－—~～至到]\s*", number_text, maxsplit=1)
    start = chapter_number(f"第{tokens[0]}章")
    end = chapter_number(f"第{tokens[1]}章") if len(tokens) == 2 else start
    if start is None or end is None:
        return None
    return start, end


def preferred_declared_chapter_title(
    link_title: str,
    page_title: str,
    parts: list[tuple[str, str]],
) -> str:
    """Trust a fetched-page range when its body headings independently confirm it."""
    page_declared = normalized_link_chapter_title(page_title)
    link_span = chapter_span(link_title)
    page_span = chapter_span(page_declared)
    if not page_span or page_span == link_span:
        return link_title
    body_spans = [chapter_span(title) for title, _ in parts]
    body_numbers = [span[0] for span in body_spans if span and span[0] == span[1]]
    expected = list(range(page_span[0], page_span[1] + 1))
    if body_numbers == expected:
        return page_declared
    return link_title


def replace_leaf_chapter_number(title: str, number: int) -> str:
    matches = [
        match
        for match in TOC_ORDINAL_RE.finditer(title)
        if match.group("unit") in {"章", "话", "回", "节", "集"}
    ]
    if not matches:
        return title
    match = matches[-1]
    return title[:match.start()] + f"第{number}{match.group('unit')}" + title[match.end():]


def reconcile_chapter_ranges(
    declared_title: str,
    parts: list[tuple[str, str]],
    allow_declared_gap_filling: bool = True,
    correction_reports: list[str] | None = None,
) -> list[tuple[str, str]]:
    """Remove overlaps and fill implicit gaps inside a declared range page."""
    declared = chapter_span(declared_title)
    has_declared_range = bool(declared and declared[1] > declared[0])
    reconciled = parts
    if has_declared_range and declared:
        expected_numbers = list(range(declared[0], declared[1] + 1))
        part_spans = [chapter_span(title) for title, _ in parts]
        actual_numbers = [
            span[0]
            for span in part_spans
            if span and span[0] == span[1]
        ]
        if (
            len(parts) == len(expected_numbers)
            and len(actual_numbers) == len(parts)
            and sorted(actual_numbers) == expected_numbers
            and actual_numbers != expected_numbers
        ):
            reconciled = sorted(
                parts,
                key=lambda part: chapter_span(part[0])[0],
            )
            part_spans = [chapter_span(title) for title, _ in reconciled]
            actual_numbers = [span[0] for span in part_spans if span]
        if (
            len(parts) == len(expected_numbers)
            and len(actual_numbers) == len(parts)
            and actual_numbers != expected_numbers
            and all(declared[0] <= number <= declared[1] for number in actual_numbers)
        ):
            actual_counts = Counter(actual_numbers)
            expected_counts = Counter(expected_numbers)
            mismatches = [
                index
                for index, (actual, expected) in enumerate(
                    zip(actual_numbers, expected_numbers)
                )
                if actual != expected
            ]
            positional_matches = len(expected_numbers) - len(mismatches)
            duplicate_mistakes = bool(mismatches) and all(
                actual_counts[actual_numbers[index]]
                > expected_counts[actual_numbers[index]]
                and actual_counts[expected_numbers[index]]
                < expected_counts[expected_numbers[index]]
                for index in mismatches
            )
            distinct_named_duplicates = True
            for index in mismatches:
                repeated_number = actual_numbers[index]
                repeated_titles = [
                    title
                    for (title, _), number in zip(parts, actual_numbers)
                    if number == repeated_number
                ]
                suffixes = []
                for repeated_title in repeated_titles:
                    ordinal_matches = list(TOC_ORDINAL_RE.finditer(repeated_title))
                    suffix = (
                        repeated_title[ordinal_matches[-1].end():].strip(" ：:、，,.-—")
                        if ordinal_matches else ""
                    )
                    suffixes.append(canonical_heading(suffix))
                if (
                    len(repeated_titles) < 2
                    or any(not suffix for suffix in suffixes)
                    or len(set(suffixes)) != len(suffixes)
                ):
                    distinct_named_duplicates = False
                    break
            enough_anchors = positional_matches >= max(1, len(expected_numbers) // 2)
            if duplicate_mistakes and distinct_named_duplicates and enough_anchors:
                corrected_parts: list[tuple[str, str]] = []
                for index, ((title, body), expected) in enumerate(
                    zip(parts, expected_numbers)
                ):
                    if index in mismatches:
                        corrected_title = replace_leaf_chapter_number(title, expected)
                        if correction_reports is not None:
                            correction_reports.append(
                                "✓ 【已自动修正】网页重复章号："
                                f"“{normalize_chapter_title_spacing(title)}” → "
                                f"“{normalize_chapter_title_spacing(corrected_title)}”；"
                                f"依据页面声明“{normalize_chapter_title_spacing(declared_title)}”"
                                "及前后连续章号。"
                            )
                        corrected_parts.append((corrected_title, body))
                    else:
                        corrected_parts.append((title, body))
                reconciled = corrected_parts
                part_spans = [chapter_span(title) for title, _ in reconciled]
                actual_numbers = [span[0] for span in part_spans if span]
        matching_prefix = 0
        for actual, expected in zip(actual_numbers, expected_numbers):
            if actual != expected:
                break
            matching_prefix += 1
        required_prefix = min(2, max(1, len(expected_numbers) - 1))
        if (
            len(parts) == len(expected_numbers)
            and len(actual_numbers) == len(parts)
            and actual_numbers != expected_numbers
            and matching_prefix >= required_prefix
        ):
            # A later copied heading may retain an old three-digit chapter
            # number.  When the page range, item count, and leading sequence
            # agree, position is stronger evidence than those isolated labels.
            reconciled = [
                (replace_leaf_chapter_number(title, expected), body)
                for expected, (title, body) in zip(expected_numbers, parts)
            ]
        numeric_parts = [
            (title, body)
            for title, body in reconciled
            if not chapter_span(title)
            or declared[0] <= chapter_span(title)[0] <= declared[1]
        ]
        if numeric_parts:
            reconciled = numeric_parts

    spans = [chapter_span(title) for title, _ in reconciled]
    output: list[tuple[str, str]] = []
    for index, ((title, body), span) in enumerate(zip(reconciled, spans)):
        if not span:
            output.append((title, body))
            continue
        start, end = span
        next_start = next(
            (
                later_span[0]
                for later_span in spans[index + 1:]
                if later_span and later_span[0] > start
            ),
            None,
        )
        target_end = end
        if next_start is not None and start < next_start <= end:
            target_end = next_start - 1
        elif (
            allow_declared_gap_filling
            and has_declared_range
            and declared
            and next_start is not None
            and next_start > start + 1
            and end == start
        ):
            target_end = next_start - 1
        elif (
            allow_declared_gap_filling
            and has_declared_range
            and declared
            and next_start is None
            and end == start
            and start < declared[1]
        ):
            target_end = declared[1]
        if target_end != end:
            title = (
                f"第{start}-{target_end}章"
                if target_end > start
                else f"第{start}章"
            )
        output.append((title, body))
    return output


def stripped_structural_heading(line: str) -> tuple[int | None, str]:
    """Return a visible heading and its optional Markdown level."""
    stripped = line.strip()
    markdown = MARKDOWN_HEADING_RE.fullmatch(stripped)
    if not markdown:
        return None, stripped
    return len(markdown.group("marks")), markdown.group("title").strip()


def volume_hash_heading_path(line: str) -> tuple[str, str] | None:
    """Parse `第三卷：卷名#6章名` as an explicit volume/chapter path."""
    _, heading = stripped_structural_heading(line)
    match = VOLUME_HASH_HEADING_RE.fullmatch(heading)
    if not match:
        return None
    volume = normalize_ordinal_numbers(match.group("volume"))
    volume_title = match.group("volume_title").strip(" ：:·—-")
    parent = volume + (f" {volume_title}" if volume_title else "")
    chapter_number = number_token_value(
        normalize_digits(match.group("chapter_number"))
    )
    chapter_title = (match.group("chapter_title") or "").strip(" ：:·—-")
    leaf = f"第{chapter_number}章" + (
        f" {chapter_title}" if chapter_title else ""
    )
    return parent, leaf


def split_volume_hash_chapters(content: str) -> list[tuple[str, str]] | None:
    """Split volume uploads whose true chapter marker is a `#N` suffix."""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    headings: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        path = volume_hash_heading_path(line)
        if path:
            headings.append((index, f"{path[0]} · {path[1]}"))
    if not headings:
        return None
    parts: list[tuple[str, str]] = []
    for heading_index, (start, title) in enumerate(headings):
        end = (
            headings[heading_index + 1][0]
            if heading_index + 1 < len(headings)
            else len(lines)
        )
        body = "\n".join(lines[start + 1:end]).strip()
        if len(body) >= 30:
            parts.append((title, body))
    return parts or None


def split_special_phase_sections(content: str) -> list[tuple[str, str]] | None:
    """Split a named special upload containing matching （上）/（下） headings."""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    events: list[tuple[int, str, str]] = []
    for index, line in enumerate(lines):
        match = SPECIAL_PHASE_HEADING_RE.fullmatch(line)
        if match:
            label = re.sub(r"\s+", "", match.group("label"))
            events.append((index, label, f"{match.group('phase')}篇"))
    if len(events) < 2 or len({label for _, label, _ in events}) != 1:
        return None
    parts: list[tuple[str, str]] = []
    for event_index, (start, _, title) in enumerate(events):
        end = events[event_index + 1][0] if event_index + 1 < len(events) else len(lines)
        body = "\n".join(lines[start + 1:end]).strip()
        if len(body) >= 30:
            parts.append((title, body))
    return parts if len(parts) >= 2 else None


def split_easter_egg_sections(content: str) -> list[tuple[str, str]] | None:
    """Split `彩蛋一` ... `彩蛋六` into peer leaves under a 彩蛋 branch."""
    lines = [line.strip() for line in content.splitlines()]
    events: list[tuple[int, int, str]] = []
    for index, line in enumerate(lines):
        match = EASTER_EGG_HEADING_RE.fullmatch(line)
        if not match:
            continue
        number = number_token_value(normalize_digits(match.group("number")))
        subtitle = (match.group("title") or "").strip()
        leaf = f"第{number}章" + (f" {subtitle}" if subtitle else "")
        events.append((index, number, leaf))
    if len(events) < 2 or len({number for _, number, _ in events}) != len(events):
        return None
    parts: list[tuple[str, str]] = []
    for event_index, (start, _, leaf) in enumerate(events):
        end = events[event_index + 1][0] if event_index + 1 < len(events) else len(lines)
        body = "\n".join(line for line in lines[start + 1:end] if line).strip()
        if len(body) >= 30:
            parts.append((f"彩蛋 · {leaf}", body))
    return parts if len(parts) == len(events) else None


def story_label_from_content(content: str) -> str | None:
    """Read a leading named collection label without treating it as a leaf."""
    for line in content.splitlines()[:80]:
        volume_path = volume_hash_heading_path(line)
        if volume_path:
            return volume_path[0]
        _, heading = stripped_structural_heading(line)
        match = STORY_HEADING_RE.fullmatch(heading)
        if not match:
            continue
        number = number_token_value(normalize_digits(match.group("number")))
        title = (match.group("title") or "").strip()
        return f"第{number}篇" + (f" {title}" if title else "")
    return None


def named_section_title(line: str) -> str | None:
    _, heading = stripped_structural_heading(line)
    match = NAMED_SECTION_HEADING_RE.fullmatch(heading)
    if not match:
        return None
    subtitle = (match.group("title") or "").strip()
    return match.group("phase") + (f" {subtitle}" if subtitle else "")


def numbered_leaf_heading(line: str) -> str | None:
    """Return a chapter/section leaf from plain or Markdown heading syntax."""
    _, heading = stripped_structural_heading(line)
    series_number = SERIES_PAREN_NUMERIC_HEADING_RE.fullmatch(heading)
    if series_number:
        number = number_token_value(normalize_digits(series_number.group("number")))
        return f"第{number}章 {series_number.group('title').strip()}"
    special_series_number = SPECIAL_SERIES_NUMBER_HEADING_RE.fullmatch(heading)
    if special_series_number:
        number = number_token_value(
            normalize_digits(special_series_number.group("number"))
        )
        return f"第{number}章"
    zero_padded = ZERO_PADDED_HEADING_RE.fullmatch(heading)
    if zero_padded:
        number = int(normalize_digits(zero_padded.group("number")))
        title = zero_padded.group("title").strip()
        return f"第{number}章" + (f" {title}" if title else "")
    if PROSE_CHAPTER_REFERENCE_RE.fullmatch(heading):
        return None
    if not CHAPTER_HEADING_RE.fullmatch(heading):
        return None
    matches = list(TOC_ORDINAL_RE.finditer(heading))
    if not matches or matches[-1].group("unit") not in {"章", "话", "回", "节", "集"}:
        return None
    return normalize_ordinal_numbers(heading)


def split_story_hierarchy(content: str) -> list[tuple[str, str]] | None:
    """Split 篇 collections containing Markdown and 上/中/下 subsections."""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    events: list[tuple[int, str, str]] = []
    current_section: str | None = None
    chapter_count = 0
    section_count = 0
    for index, line in enumerate(lines):
        if line.startswith(EXPLICIT_HEADING_PREFIX):
            explicit_title = line[len(EXPLICIT_HEADING_PREFIX):].strip()
            if chapter_span(explicit_title):
                title = (
                    f"{current_section} · {explicit_title}"
                    if current_section
                    else explicit_title
                )
                events.append((index, "chapter", title))
                chapter_count += 1
                continue
        section = named_section_title(line)
        if section:
            current_section = section
            events.append((index, "section", section))
            section_count += 1
            continue
        chapter = numbered_leaf_heading(line)
        if chapter:
            title = f"{current_section} · {chapter}" if current_section else chapter
            events.append((index, "chapter", title))
            chapter_count += 1

    if not chapter_count and section_count < 2:
        return None
    wanted_kind = "chapter" if chapter_count else "section"
    parts: list[tuple[str, str]] = []
    for event_index, (start, kind, title) in enumerate(events):
        if kind != wanted_kind:
            continue
        end = (
            events[event_index + 1][0]
            if event_index + 1 < len(events)
            else len(lines)
        )
        body = "\n".join(lines[start + 1:end]).strip()
        if len(body) >= 30:
            parts.append((title, body))
    return parts or None


def strip_article_preamble(content: str) -> str:
    """Remove repeated forum title/author/word-count lines from fallback pages."""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    index = 0
    while index < min(len(lines), 20):
        line = lines[index]
        publication = re.match(
            r"^(?:\d{4}(?:年|[/_-])\d{1,2}(?:月|[/_-])\d{1,2}日?)?"
            r".*?字数\s*[：:]\s*[0-9,，]+\s*字\s*(?P<body>.*)$",
            line,
        )
        if publication:
            body = publication.group("body").strip()
            if body:
                lines[index] = body
                break
            index += 1
            continue
        if (
            re.fullmatch(r"【[^】]{1,200}】.*", line)
            or re.match(r"^(?:作者|原作|标签)\s*[：:]", line)
            or re.match(r"^字数\s*[：:]\s*[0-9,，]+", line)
            or re.match(r"^(?:送交者|回复)\s*[：:]", line)
        ):
            index += 1
            continue
        break
    return "\n".join(lines[index:]).strip()


def body_preamble_chapter_title(content: str) -> str | None:
    """Read a body-level `【作品】（第N章 标题）` or `【作品】（N）` marker."""
    for line in content.splitlines()[:20]:
        stripped = line.strip()
        wrapped = re.fullmatch(
            r"【[^】]{1,160}】\s*[（(]\s*"
            r"(?P<title>第\s*"
            r"[0-9０-９一二三四五六七八九十百千两〇零]+\s*"
            r"[章节回话篇卷集](?:[^）)]{0,120})?)\s*[）)]",
            stripped,
        )
        if wrapped:
            return normalize_ordinal_numbers(wrapped.group("title").strip())
        single = CHAPTER_SINGLE_RE.fullmatch(stripped)
        if single:
            return f"第{number_token_value(single.group(1))}章"
    return None


def inject_missing_preamble_heading(
    content: str,
    article: str,
    declared_title: str,
) -> str:
    """Restore a first chapter title that exists only in the body's wrapper."""
    title = body_preamble_chapter_title(content)
    span = chapter_span(title) if title else None
    if not title or not span:
        return article
    existing = {
        chapter_span(heading)[0]
        for line in article.splitlines()
        if (heading := numbered_leaf_heading(line))
        and chapter_span(heading)
    }
    if span[0] in existing:
        return article
    labels, remainder = toc_components(title)
    declared = chapter_span(declared_title)
    if labels and not remainder and declared and declared[0] <= span[0] <= declared[1]:
        named = re.search(
            r"[《「](?P<title>[^》」\n]{1,80})[》」]\s*作为章节名",
            content,
        )
        if named:
            title += f" {named.group('title').strip()}"
    return f"{title}\n{article}"


def normalize_if_route_body_heading(content: str) -> str:
    """Separate a Cool18 inline IF-route heading from its first prose line."""
    output: list[str] = []
    converted = False
    for line in content.splitlines():
        stripped = line.strip()
        match = IF_ROUTE_BODY_HEADING_RE.fullmatch(stripped) if not converted else None
        if not match:
            output.append(line)
            continue
        output.append(EXPLICIT_HEADING_PREFIX + f"{match.group('phase')}篇")
        body = match.group("body").strip()
        if body:
            output.append(body)
        converted = True
    return "\n".join(output)


def normalize_declared_bare_headings(
    content: str,
    declared_title: str,
) -> str:
    """Split `96正文……` only when 96 is inside the page's declared range."""
    declared = chapter_span(declared_title) or chapter_span(
        normalized_link_chapter_title(declared_title)
    )
    if not declared or declared[1] <= declared[0]:
        return content
    existing_numbers = {
        span[0]
        for line in content.splitlines()
        if (heading := numbered_leaf_heading(line))
        and (span := chapter_span(heading))
        and span[0] == span[1]
    }
    punctuated_numbers = {
        number_token_value(normalize_digits(match.group("number")))
        for line in content.splitlines()
        if (match := PUNCTUATED_NUMERIC_HEADING_RE.fullmatch(line.strip()))
        and declared[0]
        <= number_token_value(normalize_digits(match.group("number")))
        <= declared[1]
    }
    marker_numbers = {
        number_token_value(normalize_digits(match.group("number")))
        for line in content.splitlines()
        if (match := BARE_NUMERIC_MARKER_RE.fullmatch(line.strip()))
        and declared[0]
        <= number_token_value(normalize_digits(match.group("number")))
        <= declared[1]
    }
    plain_numbers = {
        number_token_value(normalize_digits(match.group("number")))
        for line in content.splitlines()
        if (match := PLAIN_NUMERIC_MARKER_RE.fullmatch(line.strip()))
        and declared[0]
        <= number_token_value(normalize_digits(match.group("number")))
        <= declared[1]
    }
    referenced_titles: dict[int, str] = {}
    for match in re.finditer(
        r"第\s*(?P<number>"
        r"[0-9０-９一二三四五六七八九十百千两〇零]+)\s*"
        r"[章节回话篇卷集]\s*[《「](?P<title>[^》」\n]{1,100})[》」]",
        content,
    ):
        referenced_titles[number_token_value(normalize_digits(match.group("number")))] = (
            match.group("title").strip()
        )
    output: list[str] = []
    # Never discard prose before the first newly recognized dotted heading.
    # If a page declared as 3-9 only labels 6., 7., 8., 9., retain the prefix
    # as a reviewable 3-5 range instead of silently starting at chapter 6.
    boundary_numbers = (
        existing_numbers | punctuated_numbers | marker_numbers | plain_numbers
    )
    if boundary_numbers and min(boundary_numbers) > declared[0]:
        prefix_end = min(boundary_numbers) - 1
        prefix_number = (
            str(declared[0])
            if prefix_end == declared[0]
            else f"{declared[0]}-{prefix_end}"
        )
        output.append(EXPLICIT_HEADING_PREFIX + f"第{prefix_number}章")
    for line in content.splitlines():
        punctuated = PUNCTUATED_NUMERIC_HEADING_RE.fullmatch(line.strip())
        marker = BARE_NUMERIC_MARKER_RE.fullmatch(line.strip())
        plain = PLAIN_NUMERIC_MARKER_RE.fullmatch(line.strip())
        bare = re.match(
            r"^(?P<number>[0-9０-９]{1,4})(?P<body>[\u3400-\u9fff]\S.*)$",
            line.strip(),
        )
        numeric = punctuated or marker or plain or bare
        number = (
            number_token_value(normalize_digits(numeric.group("number")))
            if numeric
            else None
        )
        if (
            numeric
            and number is not None
            and declared[0] <= number <= declared[1]
            and number not in existing_numbers
        ):
            # `24.新旅程` / `27．比试` is a complete chapter heading.
            # The older `96正文……` form is instead a chapter number glued to
            # its first prose line, so that prose must remain in the body.
            subtitle = (
                punctuated.group("title").strip()
                if punctuated
                else referenced_titles.get(number, "")
            )
            heading = f"第{number}章" + (f" {subtitle}" if subtitle else "")
            output.append(heading)
            if bare:
                output.append(bare.group("body").strip())
        else:
            output.append(line)
    return "\n".join(output)


def prepare_mixed_chapter_lines(content: str) -> list[str]:
    """Normalize old forum conventions such as （2） and 第一部１正文."""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    directory_lines = [
        index
        for index, line in enumerate(lines)
        if line.startswith("【")
        and (CHAPTER_SINGLE_RE.fullmatch(line) or CHAPTER_RANGE_RE.search(line))
    ]
    if len(directory_lines) >= 3:
        for index in range(directory_lines[-1] + 1, len(lines)):
            if PART_ONLY_RE.fullmatch(lines[index]) or PART_INLINE_CHAPTER_RE.match(lines[index]):
                lines = lines[index:]
                break

    prepared: list[str] = []
    current_part: str | None = None
    expect_part_first_chapter = False
    for line in lines:
        parenthesized_special = PAREN_SPECIAL_SERIES_NUMBER_HEADING_RE.fullmatch(line)
        if parenthesized_special:
            kind = parenthesized_special.group("kind")
            kind = (
                "IF线"
                if IF_ROUTE_RE.search(kind)
                else "彩蛋"
                if re.search(r"彩蛋", kind)
                else "番外"
            )
            label = parenthesized_special.group("label").strip(" ：:·—-")
            number = number_token_value(
                normalize_digits(parenthesized_special.group("number"))
            )
            prepared.append(
                EXPLICIT_HEADING_PREFIX
                + " · ".join((kind, label, f"第{number}章"))
            )
            continue
        special_series_number = SPECIAL_SERIES_NUMBER_HEADING_RE.fullmatch(line)
        if special_series_number:
            number = number_token_value(
                normalize_digits(special_series_number.group("number"))
            )
            prepared.append(EXPLICIT_HEADING_PREFIX + f"第{number}章")
            continue

        branch_heading = BRANCH_PREFIXED_CHAPTER_HEADING_RE.fullmatch(line)
        if branch_heading:
            # Preserve an explicit body branch. It can correct a misleading
            # upload-number link and later becomes the page's TOC parent.
            branch = normalize_branch_label(branch_heading.group("branch"))
            prepared.append(
                EXPLICIT_HEADING_PREFIX
                + branch
                + " · "
                + normalize_digits(branch_heading.group("title").strip())
            )
            continue

        upload_heading = UPLOAD_PREFIXED_CHAPTER_HEADING_RE.fullmatch(line)
        if upload_heading:
            # Some authors leave the post/upload number in front of the real
            # chapter title, such as `10第六章尾随`.
            prepared.append(
                EXPLICIT_HEADING_PREFIX
                + normalize_digits(upload_heading.group("title").strip())
            )
            continue

        part_only = PART_ONLY_RE.fullmatch(line)
        if part_only:
            current_part = normalize_part_label(line)
            expect_part_first_chapter = True
            continue

        part_inline = PART_INLINE_CHAPTER_RE.match(line)
        if part_inline:
            current_part = normalize_part_label(part_inline.group("part"))
            expect_part_first_chapter = False
            number = normalize_digits(part_inline.group("number"))
            title = f"第{number}章"
            if current_part:
                title = f"{current_part} · {title}"
            prepared.append(EXPLICIT_HEADING_PREFIX + title)
            body = (part_inline.group("body") or "").strip()
            if body:
                prepared.append(body)
            continue

        if expect_part_first_chapter and current_part:
            bare_number = re.match(
                r"^(?P<number>[0-9０-９]{1,4})\s*(?P<body>\S.*)?$",
                line,
            )
            expect_part_first_chapter = False
            if bare_number:
                number = normalize_digits(bare_number.group("number"))
                prepared.append(
                    EXPLICIT_HEADING_PREFIX + f"{current_part} · 第{number}章"
                )
                body = (bare_number.group("body") or "").strip()
                if body:
                    prepared.append(body)
                continue

        parenthesized = PAREN_NUMERIC_HEADING_RE.fullmatch(line)
        if parenthesized:
            start = normalize_digits(parenthesized.group("start"))
            end = parenthesized.group("end")
            number = f"{start}-{normalize_digits(end)}" if end else start
            title = f"第{number}章"
            if current_part:
                title = f"{current_part} · {title}"
            prepared.append(EXPLICIT_HEADING_PREFIX + title)
            body = (parenthesized.group("body") or "").strip()
            if body:
                prepared.append(body)
            continue

        if current_part and CHAPTER_HEADING_RE.fullmatch(line):
            prepared.append(
                EXPLICIT_HEADING_PREFIX + f"{current_part} · {normalize_digits(line)}"
            )
        else:
            prepared.append(line)
    return prepared


def split_chapters(fallback_title: str, content: str) -> list[tuple[str, str]]:
    """Split a forum installment page when it visibly contains several chapters."""
    content = normalize_if_route_body_heading(content)
    article = strip_article_preamble(content)
    article = inject_missing_preamble_heading(content, article, fallback_title)
    article = normalize_declared_bare_headings(article, fallback_title)
    easter_eggs = split_easter_egg_sections(article)
    if easter_eggs:
        return easter_eggs
    special_phases = split_special_phase_sections(article)
    if special_phases:
        return special_phases
    volume_parts = split_volume_hash_chapters(article)
    if volume_parts:
        return volume_parts
    story_parts = split_story_hierarchy(article)
    if story_parts:
        return story_parts
    content = article
    lines = separate_embedded_headings(prepare_mixed_chapter_lines(content))
    numbered_headings: list[tuple[int, str]] = []
    special_headings: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        if line.startswith(EXPLICIT_HEADING_PREFIX):
            title = line[len(EXPLICIT_HEADING_PREFIX):]
            if not PROSE_CHAPTER_REFERENCE_RE.fullmatch(title):
                numbered_headings.append((index, title))
            continue
        match = CHAPTER_HEADING_IN_LINE_RE.search(line)
        if match and not PROSE_CHAPTER_REFERENCE_RE.fullmatch(match.group("title")):
            # A heading normally starts a line. Cool18's index links share a line
            # with the first heading, separated by a closing 】 / ] / ).
            prefix = line[:match.start()].strip()
            if not prefix or re.search(r"[】）\]\)]\s*$", prefix):
                numbered_headings.append((index, match.group("title").strip()))
        special_title = special_heading_title(line)
        if special_title:
            special_headings.append((index, special_title))
    # Numbered headings describe the main text. A special page may repeat its
    # title in the forum header and article body; the last occurrence is the
    # useful article heading.
    if not numbered_headings and special_headings:
        special_start, special_title = special_headings[-1]
        preamble = "\n".join(lines[:special_start]).strip()
        special_body = "\n".join(lines[special_start + 1:]).strip()
        if len(preamble) >= 30 and len(special_body) >= 30:
            return [(fallback_title, preamble), (special_title, special_body)]
    headings = numbered_headings or (special_headings[-1:] if special_headings else [])
    if not headings:
        return [(fallback_title, content)]
    chapters: list[tuple[str, str]] = []
    for chapter_index, (start, title) in enumerate(headings):
        end = headings[chapter_index + 1][0] if chapter_index + 1 < len(headings) else len(lines)
        body = "\n".join(lines[start + 1:end]).strip()
        if len(body) >= 30:
            chapters.append((title, body))
    return chapters or [(fallback_title, content)]


def merge_special_page(
    link_title: str,
    parts: list[tuple[str, str]],
    page_title: str = "",
) -> tuple[str, str]:
    """Keep a special installment as one TOC entry, with optional subheadings."""
    title_candidates = [
        special_display_title(value)
        for value in (link_title, page_title)
        if value.strip()
    ]
    title = max(
        title_candidates or ["番外篇"],
        key=lambda value: (
            value not in {"番外", "番外篇"},
            len(canonical_heading(value)),
        ),
    )
    contains_numbered_sections = any(CHAPTER_RE.search(part_title) for part_title, _ in parts)
    if not contains_numbered_sections:
        # A special page is sometimes split into an introductory fragment and
        # a second generic “番外” fragment. Both belong to the same page. The
        # old first-item shortcut silently discarded almost the entire story.
        return title, "\n".join(
            part_body.strip()
            for _, part_body in parts
            if part_body.strip()
        )
    body_lines: list[str] = []
    for part_title, part_body in parts:
        body_lines.append(SUBHEADING_PREFIX + part_title)
        body_lines.extend(line for line in part_body.splitlines() if line.strip())
    return title, "\n".join(body_lines)


def is_distinct_numbered_special_series(
    parts: list[tuple[str, str]],
) -> bool:
    """Keep explicit `番外 · 系列 · 第N章` items as separate TOC leaves."""
    if len(parts) < 2:
        return False
    paths = [explicit_hierarchy_path(title) or toc_path(title) for title, _ in parts]
    parents = [tuple(path[:-1]) for path in paths if len(path) >= 2]
    return bool(
        len(parents) == len(paths)
        and len(set(parents)) == 1
        and parents[0]
        and is_special_chapter_title(parents[0][0])
        and all(
            (span := chapter_span(path[-1]))
            and span[0] == span[1]
            for path in paths
        )
    )


def is_numbered_chapter_sequence(parts: list[tuple[str, str]]) -> bool:
    """Return True when a page already exposes two or more numbered leaves."""
    if len(parts) < 2:
        return False
    return all(
        (span := chapter_span((explicit_hierarchy_path(title) or toc_path(title))[-1]))
        and span[0] == span[1]
        for title, _ in parts
    )


def qualify_numbered_special_series(
    link_text: str,
    parts: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Place numbered 番外/彩蛋/IF leaves under a shared top-level branch."""
    if not is_numbered_chapter_sequence(parts):
        return parts
    if not (
        re.search(r"番外|彩蛋", link_text)
        or IF_ROUTE_RE.search(link_text)
    ):
        return parts
    paths = [explicit_hierarchy_path(title) or toc_path(title) for title, _ in parts]
    if all(len(path) >= 2 and is_special_chapter_title(path[0]) for path in paths):
        return parts
    parent = (
        "IF线"
        if IF_ROUTE_RE.search(link_text)
        else "彩蛋"
        if re.search(r"彩蛋", link_text)
        else "番外"
    )
    return [(f"{parent} · {title}", body) for title, body in parts]


def deduplicate_overlapping_chapters(
    chapters: list[tuple[str, str]],
) -> tuple[list[tuple[str, str]], int]:
    """Merge split chapters and remove near-identical copies across branches."""
    kept: list[tuple[str, str]] = []
    indices_by_leaf: dict[str, list[int]] = {}
    removed = 0
    for title, body in chapters:
        title_key = re.sub(r"\s+", "", title)
        body_key = re.sub(r"\s+", "", body)
        path = explicit_hierarchy_path(title) or toc_path(title)
        leaf_key = re.sub(r"\s+", "", path[-1] if path else title)
        duplicate_index: int | None = None
        for index in indices_by_leaf.get(leaf_key, []):
            previous_title, previous_body = kept[index]
            previous_path = explicit_hierarchy_path(previous_title) or toc_path(
                previous_title
            )
            same_parent = path[:-1] == previous_path[:-1]
            previous_title_key = re.sub(r"\s+", "", previous_title)
            previous_body_key = re.sub(r"\s+", "", kept[index][1])
            contained = body_key in previous_body_key or previous_body_key in body_key
            current_compact = re.sub(r"[^0-9A-Za-z\u3400-\u9fff]", "", body)
            previous_compact = re.sub(
                r"[^0-9A-Za-z\u3400-\u9fff]",
                "",
                previous_body,
            )
            length_ratio = min(len(current_compact), len(previous_compact)) / max(
                len(current_compact), len(previous_compact), 1
            )
            near_identical = bool(
                min(len(current_compact), len(previous_compact)) >= 200
                and length_ratio >= 0.90
                and SequenceMatcher(
                    None,
                    current_compact,
                    previous_compact,
                ).ratio()
                >= 0.985
            )
            # Equal chapter numbers in different explicit parts are independent
            # leaves. A sequel may deliberately restart at 第1章 even when it
            # quotes or adapts material from the original part.
            if same_parent and (contained or near_identical):
                duplicate_index = index
                prefer_current = len(path) < len(previous_path) or (
                    len(path) == len(previous_path)
                    and len(body_key) > len(previous_body_key)
                )
                if prefer_current:
                    kept[index] = (title, body)
                removed += 1
                break
            if previous_title_key == title_key and index == len(kept) - 1:
                kept[index] = (previous_title, f"{previous_body.rstrip()}\n\n{body.lstrip()}")
                duplicate_index = index
                removed += 1
                break
        if duplicate_index is None:
            indices_by_leaf.setdefault(leaf_key, []).append(len(kept))
            kept.append((title, body))
    return kept, removed


def reconcile_cross_page_overlaps(
    chapters: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Shorten a range when the next downloaded page starts inside its tail."""
    reconciled = list(chapters)
    for index in range(len(reconciled) - 1):
        title, body = reconciled[index]
        next_title, _ = reconciled[index + 1]
        path = explicit_hierarchy_path(title) or toc_path(title)
        next_path = explicit_hierarchy_path(next_title) or toc_path(next_title)
        if not path or not next_path or path[:-1] != next_path[:-1]:
            continue
        current_span = chapter_span(path[-1])
        next_span = chapter_span(next_path[-1])
        if not current_span or not next_span:
            continue
        start, end = current_span
        next_start = next_span[0]
        if not (start < next_start <= end):
            continue
        matches = list(TOC_ORDINAL_RE.finditer(title))
        if not matches:
            continue
        match = matches[-1]
        unit = match.group("unit")
        replacement = (
            f"第{start}{unit}"
            if next_start == start + 1
            else f"第{start}-{next_start - 1}{unit}"
        )
        reconciled[index] = (
            title[:match.start()] + replacement + title[match.end():],
            body,
        )
    return reconciled


def page_part_label(
    page_title: str,
    page_chapters: list[tuple[str, str]],
) -> str | None:
    """Find an explicit part marker from split headings or a series marker."""
    for chapter_title, _ in page_chapters:
        explicit_path = explicit_hierarchy_path(chapter_title)
        if (
            explicit_path
            and PARALLEL_VERSION_PART_RE.fullmatch(explicit_path[0])
        ):
            return explicit_path[0]
        labels, _ = toc_components(chapter_title)
        if labels and labels[0].endswith("部"):
            return labels[0]
    direct = normalize_part_label(page_title)
    if direct:
        return direct
    series = re.search(
        r"系列\s*[（(]\s*"
        r"([0-9０-９一二三四五六七八九十百千两〇零]+)"
        r"\s*[）)]",
        page_title,
    )
    if not series:
        return None
    number = normalize_digits(series.group(1))
    return f"第{number}部"


def named_collection_label_from_page(
    page_title: str,
    book_title: str,
) -> str | None:
    """Read a named special/related-work label from the fetched page itself."""
    wrapped = re.search(r"【(?P<title>[^】]{2,160})】", page_title)
    if not wrapped:
        return None
    work = re.sub(r"\s+", " ", wrapped.group("title")).strip()
    special = re.search(
        r"番外(?:篇)?\s*(?P<number>"
        r"[0-9０-９一二三四五六七八九十百千两〇零]+)"
        r"\s*(?:[：:]\s*(?P<title>\S.*))?$",
        work,
    )
    if special:
        return normalize_special_series_label(
            special.group(0),
            special.group("title") or "",
        )

    related = re.fullmatch(r"(?P<base>\S{2,100})之(?P<title>\S{2,40})", work)
    if not related:
        return None
    base_key = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", related.group("base").lower())
    book_key = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", book_title.lower())
    return related.group("title") if book_key.endswith(base_key) else None


def page_part_alias(page_title: str) -> str | None:
    """Extract a subtitle following 系列（二） for matching inconsistent pages."""
    match = re.search(
        r"系列\s*[（(]\s*[0-9０-９一二三四五六七八九十百千两〇零]+"
        r"\s*[）)]\s*([^】（(]{2,30})",
        page_title,
    )
    return match.group(1).strip(" ：:—-") if match else None


def has_part_prefix(title: str) -> bool:
    labels, _ = toc_components(title)
    return bool(labels and labels[0].endswith("部"))


def single_link_number(text: str) -> int | None:
    installment = parse_installment_link(text)
    if (
        installment
        and installment.numeric_start is not None
        and installment.numeric_start == installment.numeric_end
        and len(installment.leaf_path) == 1
    ):
        return installment.numeric_start
    match = CHAPTER_SINGLE_RE.search(text)
    return number_token_value(match.group(1)) if match else None


def reliable_link_parent_units(
    resolved_pages: list[tuple[DownloadedPage, str | None]],
) -> dict[str, str]:
    """Validate when consecutive link numbers are genuine parent chapters."""
    groups: dict[str, list[DownloadedPage]] = {}
    for page, part_label in resolved_pages:
        if (
            is_ordinal_part_label(part_label)
            and single_link_number(page.link_text) is not None
        ):
            groups.setdefault(part_label, []).append(page)

    reliable: dict[str, str] = {}
    for part_label, pages in groups.items():
        numbers = sorted({single_link_number(page.link_text) for page in pages})
        if len(numbers) < 3 or numbers != list(range(numbers[0], numbers[-1] + 1)):
            continue
        confirmed_units: list[str] = []
        for page in pages:
            link_number = single_link_number(page.link_text)
            if link_number is None:
                continue
            for title, _ in page.chapters:
                normalized = normalize_ordinal_numbers(title)
                matches = [
                    match
                    for match in TOC_ORDINAL_RE.finditer(normalized)
                    if match.group("unit") in {"章", "话", "回", "集"}
                ]
                if matches and number_token_value(matches[0].group("number").split("-")[0]) == link_number:
                    confirmed_units.append(matches[0].group("unit"))
                    break
        if len(confirmed_units) >= 2:
            reliable[part_label] = max(
                set(confirmed_units),
                key=confirmed_units.count,
            )
    return reliable


def nest_page_under_link_parent(
    page: DownloadedPage,
    parent_unit: str,
) -> list[tuple[str, str]]:
    """Use a validated link number as parent, and body numbers as children."""
    link_number = single_link_number(page.link_text)
    if link_number is None:
        return [
            (normalize_ordinal_numbers(title), body)
            for title, body in page.chapters
        ]
    parent = f"第{link_number}{parent_unit}"
    nested: list[tuple[str, str]] = []
    for index, (title, body) in enumerate(page.chapters):
        normalized = normalize_ordinal_numbers(title)
        span = chapter_span(normalized)
        if index == 0 and span and span[0] == link_number:
            nested.append((normalized, body))
            continue
        if not span:
            nested.append((parent, body))
            continue
        matches = [
            match
            for match in TOC_ORDINAL_RE.finditer(normalized)
            if match.group("unit") in {"章", "话", "回", "节", "集"}
        ]
        match = matches[-1]
        remainder = normalized[match.end():].strip(" 、，,:：.．—-")
        child_number = str(span[0]) if span[0] == span[1] else f"{span[0]}-{span[1]}"
        child_label = f"{child_number}、{remainder}" if remainder else child_number
        if "、" in child_label:
            nested.append((f"{parent}{child_label}", body))
        else:
            nested.append((f"{parent}（{child_label}）", body))
    return nested


def sort_downloaded_chapters(
    chapters: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Sort a multi-part book by semantic part/chapter numbers, stably."""
    indexed = list(enumerate(chapters))
    named_root_order: dict[str, int] = {}
    for _, (title, _) in indexed:
        path = explicit_hierarchy_path(title) or toc_path(title)
        if path and not is_ordinal_part_label(path[0]):
            named_root_order.setdefault(path[0], len(named_root_order))

    def key(item: tuple[int, tuple[str, str]]) -> tuple[int, int, int, int]:
        original_index, (title, _) = item
        path = explicit_hierarchy_path(title) or toc_path(title)
        part_number = (
            chapter_number(path[0])
            if path and is_ordinal_part_label(path[0])
            else None
        )
        if part_number is None:
            root = path[0] if path else title
            return (
                10**8,
                named_root_order.get(root, 10**8),
                0,
                original_index,
            )
        chapter_label = path[1] if len(path) >= 2 else ""
        stage = special_chapter_stage(chapter_label)
        number = chapter_number(chapter_label)
        return (
            part_number,
            stage,
            number if number is not None else 10**7,
            original_index,
        )

    return [chapter for _, chapter in sorted(indexed, key=key)]


def separate_embedded_headings(lines: list[str]) -> list[str]:
    """Split headings appended to the end of a preceding prose/metadata line."""
    separated: list[str] = []
    for line in lines:
        match = CHAPTER_HEADING_IN_LINE_RE.search(line)
        if not match:
            separated.append(line)
            continue
        prefix = line[:match.start()].strip()
        heading = match.group("title").strip()
        if not prefix:
            separated.append(heading)
            continue
        is_link_header = prefix.count("【") >= 2 and prefix.endswith(("】", "）", "]", ")"))
        is_continuation_marker = bool(re.fullmatch(r"[（(]\s*待续\s*[）)]", prefix))
        if is_link_header or is_continuation_marker:
            separated.append(heading)
        elif PARAGRAPH_END_RE.search(prefix):
            separated.extend((prefix, heading))
        else:
            # It may be an ordinary sentence mentioning a chapter; preserve it.
            separated.append(line)
    return separated


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip(" .")
    return (cleaned or "novel")[:100]


def merge_cleanup_candidates(
    target: dict[str, CleanupCandidate],
    candidates: Iterable[CleanupCandidate],
) -> None:
    for candidate in candidates:
        existing = target.get(candidate.key)
        if existing:
            existing.occurrences += candidate.occurrences
        else:
            target[candidate.key] = CleanupCandidate(
                candidate.key,
                candidate.text,
                candidate.reason,
                candidate.occurrences,
            )


def mark_forum_edits(body: str, candidates: dict[str, CleanupCandidate]) -> str:
    """Only decide after splitting chapters, including for verbatim standalone posts."""
    lines = body.splitlines()
    for index in reversed(range(len(lines))):
        line = lines[index].strip()
        if not line or CLEANUP_MARKER_RE.fullmatch(line):
            continue
        if not is_forum_edit(line):
            break
        candidate = make_cleanup_candidate(line, "章末论坛编辑记录")
        merge_cleanup_candidates(candidates, [candidate])
        lines[index] = f"{CLEANUP_MARKER_PREFIX}{candidate.key}_]]"
    return "\n".join(lines)


def position_author_notes(
    chapters: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Move PS/作者按 blocks to the nearest edge of their current chapter."""
    positioned: list[tuple[str, str]] = []
    for title, body in chapters:
        source_lines = body.splitlines()
        note_positions = [
            index
            for index, line in enumerate(source_lines)
            if line.startswith(AUTHOR_NOTE_RAW_PREFIX)
        ]
        if not note_positions:
            positioned.append((title, body))
            continue
        visible_count = sum(
            1
            for line in source_lines
            if line.strip()
            and not line.startswith(AUTHOR_NOTE_RAW_PREFIX)
            and not CLEANUP_MARKER_RE.fullmatch(line.strip())
        )
        first_note = note_positions[0]
        visible_before = sum(
            1
            for line in source_lines[:first_note]
            if line.strip() and not CLEANUP_MARKER_RE.fullmatch(line.strip())
        )
        is_head = visible_before <= visible_count / 2
        prefix = AUTHOR_NOTE_HEAD_PREFIX if is_head else AUTHOR_NOTE_TAIL_PREFIX

        if is_head:
            note_text = source_lines[first_note][len(AUTHOR_NOTE_RAW_PREFIX):].strip()
            consume_until = first_note + 1
            # A hard-wrapped `PS：...，` or bare `PS：` continues until the
            # first complete sentence.  Do not absorb the following正文.
            while (
                consume_until < len(source_lines)
                and not PARAGRAPH_END_RE.search(note_text)
            ):
                continuation = source_lines[consume_until].strip()
                if (
                    not continuation
                    or CLEANUP_MARKER_RE.fullmatch(continuation)
                    or continuation.startswith(AUTHOR_NOTE_RAW_PREFIX)
                    or likely_body_heading(continuation)
                ):
                    consume_until += 1 if not continuation else 0
                    if not continuation:
                        continue
                    break
                note_text += continuation
                consume_until += 1
            remaining = [
                line
                for index, line in enumerate(source_lines)
                if not first_note <= index < consume_until
            ]
            combined = [prefix + note_text, *remaining]
        else:
            prose = source_lines[:first_note]
            note_lines: list[str] = []
            pending = ""
            for line in source_lines[first_note:]:
                if CLEANUP_MARKER_RE.fullmatch(line.strip()):
                    if pending:
                        note_lines.append(prefix + pending)
                        pending = ""
                    prose.append(line)
                    continue
                visible = (
                    line[len(AUTHOR_NOTE_RAW_PREFIX):]
                    if line.startswith(AUTHOR_NOTE_RAW_PREFIX)
                    else line
                ).strip()
                if not visible:
                    continue
                if pending and not PARAGRAPH_END_RE.search(pending):
                    pending += visible
                else:
                    if pending:
                        note_lines.append(prefix + pending)
                    pending = visible
            if pending:
                note_lines.append(prefix + pending)
            combined = [*prose, *note_lines]
        positioned.append((title, "\n".join(combined).strip()))
    return positioned


def attach_unassigned_control_markers(
    source_text: str,
    chapters: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Keep review markers that occur in a preamble before the first heading."""
    if not chapters:
        return chapters

    def controls(lines: Iterable[str]) -> list[str]:
        return [
            line
            for line in lines
            if CLEANUP_MARKER_RE.fullmatch(line.strip())
            or line.startswith(AUTHOR_NOTE_RAW_PREFIX)
        ]

    missing = controls(source_text.splitlines())
    for _, body in chapters:
        for marker in controls(body.splitlines()):
            try:
                missing.remove(marker)
            except ValueError:
                pass
    if not missing:
        return chapters
    first_title, first_body = chapters[0]
    prefix = "\n".join(missing)
    chapters = list(chapters)
    chapters[0] = (first_title, f"{prefix}\n{first_body}".strip())
    return chapters


def apply_cleanup_decisions(
    chapters: list[tuple[str, str]],
    candidates: Iterable[CleanupCandidate],
    decisions: dict[str, str] | None = None,
    *, removed: list[list[dict]] | None = None,
) -> list[tuple[str, str]]:
    """Delete candidates by default, or restore those marked 保留."""
    lookup = {candidate.key: candidate for candidate in candidates}
    choices = decisions or {}
    revised: list[tuple[str, str]] = []
    for title, body in chapters:
        output: list[str] = []
        paragraphs = 0
        if removed is not None:
            removed.append([])
        for line in body.splitlines():
            marker = CLEANUP_MARKER_RE.fullmatch(line.strip())
            if not marker:
                output.append(line)
                if line.strip():
                    paragraphs += 1
                continue
            key = marker.group("key")
            candidate = lookup.get(key)
            inline = bool(marker['inline'])
            if inline and paragraphs:
                while not output[-1].strip():
                    output.pop()
            if candidate and choices.get(key, "删除") == "保留":
                if inline and paragraphs:
                    output[-1] += candidate.text
                else:
                    output.append(candidate.text)
                    paragraphs += 1
            elif candidate and removed is not None:
                record = dict(key=key, after=paragraphs, inline=inline)
                if inline and paragraphs:
                    record['offset'] = len(output[-1])
                removed[-1].append(record)
        revised.append((title, "\n".join(output).strip()))
    return revised


def epub_xhtml(title: str, body: str) -> str:
    content_parts: list[str] = []
    body_lines = body.splitlines()
    index = 0
    while index < len(body_lines):
        line = body_lines[index]
        if not line.strip():
            index += 1
            continue
        if line.startswith((AUTHOR_NOTE_HEAD_PREFIX, AUTHOR_NOTE_TAIL_PREFIX)):
            is_head = line.startswith(AUTHOR_NOTE_HEAD_PREFIX)
            prefix = AUTHOR_NOTE_HEAD_PREFIX if is_head else AUTHOR_NOTE_TAIL_PREFIX
            label = "作者独白（章首）" if is_head else "作者独白（章尾）"
            note_paragraphs: list[str] = []
            while index < len(body_lines) and body_lines[index].startswith(prefix):
                note_paragraphs.append(
                    '<p class="author-note-text" style="margin:0;text-indent:2em;line-height:1.7;">'
                    f"{html.escape(body_lines[index][len(prefix):].strip())}</p>"
                )
                index += 1
            content_parts.append(
                '<aside class="author-note" style="margin:1.5em 0;padding:0.9em 1em;'
                'border-left:0.25em solid #999;background:#f5f5f5;">'
                '<p class="author-note-label" style="margin:0 0 0.45em;text-indent:0;'
                f'font-weight:600;">{label}</p>'
                f"{''.join(note_paragraphs)}</aside>"
            )
            continue
        elif line.startswith(SUBHEADING_PREFIX):
            content_parts.append(
                '<h2 class="subheading" style="margin:2.2em 0 1.4em;'
                'font-size:1.15em;font-weight:600;line-height:1.5;text-align:center;'
                'page-break-after:avoid;">'
                f"{html.escape(line[len(SUBHEADING_PREFIX):])}</h2>"
            )
        else:
            content_parts.append(
                '<p class="body-text" style="margin:0;padding:0;text-indent:2em;'
                'text-align:justify;line-height:1.8;">'
                f"{html.escape(line)}</p>"
            )
        index += 1
    paragraphs = "\n".join(content_parts)
    return f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN" lang="zh-CN">
<head><title>{html.escape(title)}</title><meta charset="utf-8"/>
<link rel="stylesheet" type="text/css" href="styles.css"/>
<style type="text/css">{EPUB_CSS}</style></head>
<body epub:type="bodymatter" xmlns:epub="http://www.idpf.org/2007/ops"
 style="margin:0 5%;font-family:serif;font-size:1em;line-height:1.8;">
<section epub:type="chapter"><h1 class="chapter-title"
 style="margin:2.8em 0 2.2em;font-size:1.5em;font-weight:600;line-height:1.5;
 text-align:center;page-break-after:avoid;">{html.escape(title)}</h1>{paragraphs}</section>
</body></html>'''


def book_info_xhtml(metadata: BookMetadata, chapter_count: int | None = None) -> str:
    title = html.escape(metadata.title or "未命名")
    author = html.escape((metadata.author or "").strip() or "未知")
    safe_url = safe_external_url(metadata.source_url)
    if safe_url:
        escaped_url = html.escape(safe_url, quote=True)
        source_value = f'<a href="{escaped_url}">{escaped_url}</a>'
    else:
        source_value = '<span class="book-meta-muted">未提供</span>'
    status_label = html.escape(completion_status_label(metadata.status))
    count_row = (
        '<p class="book-meta-item book-chapters"><span class="book-meta-label">总计章节：</span>'
        f'<span class="book-meta-value">总计 {int(chapter_count)} 章</span></p>'
        if chapter_count is not None
        else ""
    )
    description = ""
    if metadata.description:
        paragraphs = "\n".join(
            '<p class="body-text" style="margin:0;padding:0;text-indent:2em;'
            'text-align:justify;line-height:1.8;">'
            f"{html.escape(line.strip())}</p>"
            for line in metadata.description.splitlines()
            if line.strip()
        )
        description = f'<h2 class="book-intro-title">简介</h2>{paragraphs}'
    return f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN" lang="zh-CN">
<head><title>书籍信息</title><meta charset="utf-8"/>
<link rel="stylesheet" type="text/css" href="styles.css"/>
<style type="text/css">{EPUB_CSS}</style></head>
<body epub:type="frontmatter" xmlns:epub="http://www.idpf.org/2007/ops"
 style="margin:0 8%;font-family:serif;font-size:1em;line-height:1.8;">
<section epub:type="titlepage" class="studio-titlepage"><h1 class="book-title"
 style="margin:2.4em 0 1.2em;text-align:center;font-size:1.65em;">《{title}》</h1>
<div class="book-meta-card"><p class="book-meta-item book-meta-title"><span class="book-meta-label">原文标题：</span><span class="book-meta-value">{title}</span></p>
<p class="book-meta-item book-author"><span class="book-meta-label">原文作者：</span><span class="book-meta-value">{author}</span></p>
<p class="book-meta-item book-source"><span class="book-meta-label">原文链接：</span>{source_value}</p>{count_row}<p class="book-meta-item book-status"><span class="book-meta-label">是否完结：</span><span class="book-meta-value">{status_label}</span></p></div>{description}</section></body></html>'''


EPUB_CSS = """@charset "UTF-8";
html {
  writing-mode: horizontal-tb;
}
body {
  margin: 0 5%;
  color: #1f1f1f;
  font-family: "Songti SC", "STSong", "Noto Serif CJK SC", serif;
  font-size: 1em;
  line-height: 1.8;
  -webkit-text-size-adjust: 100%;
  word-break: normal;
  overflow-wrap: break-word;
  line-break: strict;
}
h1 {
  margin: 2.8em 0 2.2em;
  font-size: 1.5em;
  font-weight: 600;
  line-height: 1.5;
  text-align: center;
  page-break-before: always;
  break-before: page;
  page-break-after: avoid;
  break-after: avoid;
}
h2 {
  margin: 2.2em 0 1.4em;
  font-size: 1.15em;
  font-weight: 600;
  line-height: 1.5;
  text-align: center;
  page-break-after: avoid;
  break-after: avoid;
}
p {
  margin: 0;
  padding: 0;
  text-align: justify;
  text-indent: 2em;
  line-height: 1.8;
  orphans: 2;
  widows: 2;
}
.studio-titlepage .book-title {
  page-break-before: auto;
  break-before: auto;
  margin: 2em 0 1.2em;
}
.book-meta-card {
  margin: 1.2em 0 2em;
  padding: 1em 1.25em;
  border: 1px solid #e6e5e2;
  border-radius: 8px;
  background: #fafaf9;
}
.book-meta-item {
  margin: 0.45em 0;
  text-indent: 0 !important;
  text-align: left !important;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.book-meta-label {
  color: #6b6b66;
  font-weight: 600;
}
.book-meta-muted {
  color: #8a8a85;
}
.book-source a {
  color: #2563eb;
  text-decoration: underline;
  text-underline-offset: 3px;
  overflow-wrap: anywhere;
}
nav {
  line-height: 1.7;
}
nav h1 {
  page-break-before: auto;
  break-before: auto;
}
nav li {
  margin: 0.35em 0;
}
nav ol ol {
  margin: 0.2em 0 0.45em;
  padding-left: 1.5em;
}
"""


def write_txt(
    path: Path,
    metadata: BookMetadata,
    chapters: list[tuple[str, str]],
) -> None:
    """Write a hierarchical UTF-8 TXT with publication-style paragraphs."""
    chapter_blocks: list[str] = []
    previous_path: list[str] = []
    for (_, content), hierarchy_path in zip(chapters, chapter_toc_paths(chapters)):
        common_depth = 0
        while (
            common_depth < len(previous_path)
            and common_depth < len(hierarchy_path)
            and previous_path[common_depth] == hierarchy_path[common_depth]
        ):
            common_depth += 1

        headings = [
            "\u3000\u3000" * depth + heading
            for depth, heading in enumerate(
                hierarchy_path[common_depth:], start=common_depth
            )
        ]
        # A repeated full path should still have a visible heading instead of
        # leaving an apparently untitled block in plain-text readers.
        if not headings and hierarchy_path:
            headings = [
                "\u3000\u3000" * (len(hierarchy_path) - 1) + hierarchy_path[-1]
            ]

        paragraphs: list[str] = []
        active_note_prefix = ""
        for line in content.splitlines():
            if line.startswith((AUTHOR_NOTE_HEAD_PREFIX, AUTHOR_NOTE_TAIL_PREFIX)):
                is_head = line.startswith(AUTHOR_NOTE_HEAD_PREFIX)
                prefix = AUTHOR_NOTE_HEAD_PREFIX if is_head else AUTHOR_NOTE_TAIL_PREFIX
                label = "作者独白（章首）" if is_head else "作者独白（章尾）"
                if active_note_prefix != prefix:
                    paragraphs.append(f"【{label}】")
                paragraphs.append("　　" + line[len(prefix):].lstrip(" \u3000"))
                active_note_prefix = prefix
            elif line.startswith(SUBHEADING_PREFIX):
                active_note_prefix = ""
                paragraphs.append(f"【{line[len(SUBHEADING_PREFIX):]}】")
            elif line.strip():
                active_note_prefix = ""
                paragraphs.append("\u3000\u3000" + line.lstrip(" \u3000"))
        chapter_blocks.append("\n\n".join(headings + paragraphs))
        previous_path = hierarchy_path
    information = [
        f"《{metadata.title}》",
        f"原文标题：{metadata.title}",
        f"原文作者：{(metadata.author or '').strip() or '未知'}",
        f"原文链接：{safe_external_url(metadata.source_url) or '未提供'}",
        f"总计章节：总计 {len(chapters)} 章",
        f"是否完结：{completion_status_label(metadata.status)}",
    ]
    if metadata.description:
        description = "\n\n".join(
            "　　" + line.lstrip(" \u3000")
            for line in metadata.description.splitlines()
            if line.strip()
        )
        information.extend(("", "简介", "", description))
    text = "\n".join(information) + "\n\n\n" + "\n\n\n".join(chapter_blocks) + "\n"
    path.write_text(text, encoding="utf-8")


def toc_components(title: str) -> tuple[list[str], str]:
    """Return ordinal hierarchy labels and the text after the deepest label."""
    matches: list[re.Match[str]] = []
    cursor = 0
    search_at = 0
    while True:
        match = TOC_ORDINAL_RE.search(title, search_at)
        if not match:
            break
        gap = title[cursor:match.start()]
        if not TOC_LEVEL_GAP_RE.fullmatch(gap):
            break
        matches.append(match)
        cursor = match.end()
        search_at = match.end()
    if not matches:
        return [], title

    labels: list[str] = []
    for match in matches:
        number = re.sub(r"\s+", "", match.group("number"))
        labels.append(f"第{number}{match.group('unit')}")
    return labels, title[cursor:].strip()


def toc_path(title: str) -> list[str]:
    """Turn a compound heading into a semantic EPUB navigation path."""
    labels, remainder = toc_components(title)
    if not labels:
        return [title]
    clean_remainder = re.sub(r"^[\s　·•/|｜—–-]+", "", remainder)
    parenthetical = TOC_PAREN_SUBSECTION_RE.match(clean_remainder)
    if parenthetical:
        start = normalize_digits(parenthetical.group("start"))
        end = parenthetical.group("end")
        labels.append(f"{start}-{normalize_digits(end)}" if end else start)
    elif TOC_NUMERIC_SUBSECTION_RE.match(clean_remainder):
        labels.append(clean_remainder)
    elif clean_remainder and SPECIAL_CHAPTER_RE.match(clean_remainder):
        # `第11章 番外：……` is one numbered chapter with a subtitle, not an
        # implicit parent/child pair. Deliberate `·` separators are still
        # expanded by explicit_hierarchy_path().
        labels[-1] += f" {clean_remainder}"
    elif remainder:
        labels[-1] += remainder if remainder[:1] in "、，,:：.．—-（(" else f" {remainder}"
    return labels


def explicit_hierarchy_path(title: str) -> list[str] | None:
    """Expand deliberate `parent · child` separators, including named series."""
    segments = [
        segment.strip()
        for segment in re.split(r"\s+·\s+", title)
        if segment.strip()
    ]
    if len(segments) < 2:
        return None
    path: list[str] = []
    for segment in segments:
        ordinal_matches = list(TOC_ORDINAL_RE.finditer(segment))
        if len(ordinal_matches) >= 2:
            # A single page can bridge two structural slices, such as
            # `第9章（下）-第10章（上）`; it is one leaf, not parent/child.
            path.append(segment)
        else:
            path.extend(toc_path(segment))
    return path


def chapter_toc_paths(chapters: list[tuple[str, str]]) -> list[list[str]]:
    """Build the context-aware navigation path for every downloaded text item."""
    components = [toc_components(title) for title, _ in chapters]
    hierarchy_counts: dict[tuple[str, ...], int] = {}
    for labels, _ in components:
        if labels:
            key = tuple(labels)
            hierarchy_counts[key] = hierarchy_counts.get(key, 0) + 1

    paths: list[list[str]] = []
    hierarchy_positions: dict[tuple[str, ...], int] = {}
    for (title, _), (labels, remainder) in zip(chapters, components):
        explicit_path = explicit_hierarchy_path(title)
        if explicit_path:
            paths.append(explicit_path)
            continue
        clean_remainder = re.sub(r"^[\s　·•/|｜—–-]+", "", remainder)
        parenthetical = TOC_PAREN_SUBSECTION_RE.match(clean_remainder)
        hierarchy_key = tuple(labels)
        repeated_deepest_level = (
            len(labels) >= 2 and hierarchy_counts.get(hierarchy_key, 0) > 1
        )
        if labels and parenthetical:
            start = normalize_digits(parenthetical.group("start"))
            end = parenthetical.group("end")
            leaf_label = f"{start}-{normalize_digits(end)}" if end else start
            path = labels + [leaf_label]
        elif labels and (
            TOC_NUMERIC_SUBSECTION_RE.match(clean_remainder)
            or repeated_deepest_level
        ):
            hierarchy_positions[hierarchy_key] = (
                hierarchy_positions.get(hierarchy_key, 0) + 1
            )
            if TOC_NUMERIC_SUBSECTION_RE.match(clean_remainder):
                leaf_label = clean_remainder
            else:
                suffix = clean_remainder.lstrip("、，,:：.．—- \t　")
                position = hierarchy_positions[hierarchy_key]
                leaf_label = f"{position}、{suffix}" if suffix else str(position)
            path = labels + [leaf_label]
        else:
            path = toc_path(title)
        paths.append(path)
    return paths


def epub_display_title(path: list[str]) -> str:
    """Keep only the useful local context in the visible chapter-page title."""
    leaf = path[-1]
    match = TOC_ORDINAL_RE.match(leaf)
    if match and match.group("unit") in {"章", "话", "回", "集"}:
        return leaf
    if len(path) >= 2:
        return f"{path[-2]} · {leaf}"
    return leaf


def build_toc(
    chapters: list[tuple[str, str]],
    paths: list[list[str]] | None = None,
) -> list[TocNode]:
    roots: list[TocNode] = []
    chapter_paths = paths if paths is not None else chapter_toc_paths(chapters)
    for index, path in enumerate(chapter_paths, 1):
        href = f"chapter-{index:04d}.xhtml"
        siblings = roots
        for depth, label in enumerate(path):
            is_leaf = depth == len(path) - 1
            node = next((item for item in siblings if item.label == label), None)
            if node is None or (is_leaf and not node.children and node.href != href):
                node = TocNode(label, href)
                siblings.append(node)
            siblings = node.children
    return roots


def render_nav_nodes(nodes: list[TocNode]) -> str:
    items: list[str] = []
    for node in nodes:
        children = render_nav_nodes(node.children) if node.children else ""
        nested = f"<ol>{children}</ol>" if children else ""
        items.append(
            f'<li><a href="{html.escape(node.href)}">{html.escape(node.label)}</a>'
            f"{nested}</li>"
        )
    return "".join(items)


def render_ncx_nodes(nodes: list[TocNode], play_order: list[int]) -> str:
    items: list[str] = []
    for node in nodes:
        play_order[0] += 1
        order = play_order[0]
        children = render_ncx_nodes(node.children, play_order)
        items.append(
            f'<navPoint id="navPoint-{order}" playOrder="{order}">'
            f"<navLabel><text>{html.escape(node.label)}</text></navLabel>"
            f'<content src="{html.escape(node.href)}"/>{children}</navPoint>'
        )
    return "".join(items)


def write_epub(
    path: Path,
    metadata: BookMetadata,
    chapters: list[tuple[str, str]],
    *, include_info: bool = True,
) -> None:
    identifier = f"urn:uuid:{uuid.uuid4()}"
    manifest = [
        "<item id=\"nav\" href=\"nav.xhtml\" media-type=\"application/xhtml+xml\" properties=\"nav\"/>",
        "<item id=\"ncx\" href=\"toc.ncx\" media-type=\"application/x-dtbncx+xml\"/>",
        "<item id=\"css\" href=\"styles.css\" media-type=\"text/css\"/>",
        "<item id=\"book-info\" href=\"book-info.xhtml\" media-type=\"application/xhtml+xml\"/>",
    ]
    spine: list[str] = ['<itemref idref="book-info"/>']
    files: list[tuple[str, str]] = [
        ("OEBPS/book-info.xhtml", book_info_xhtml(metadata, chapter_count=len(chapters)))
    ]
    if not include_info:
        manifest.pop()
        spine.clear()
        files.clear()
    chapter_paths = chapter_toc_paths(chapters)
    for index, ((_, content), chapter_path) in enumerate(
        zip(chapters, chapter_paths), 1
    ):
        filename = f"chapter-{index:04d}.xhtml"
        item_id = f"c{index}"
        manifest.append(f'<item id="{item_id}" href="{filename}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="{item_id}"/>')
        display_title = epub_display_title(chapter_path)
        files.append((f"OEBPS/{filename}", epub_xhtml(display_title, content)))
    toc = [TocNode("书籍信息", "book-info.xhtml"), *build_toc(chapters, chapter_paths)]
    if not include_info:
        toc.pop(0)
    nav_items = render_nav_nodes(toc)
    nav = f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh"><head><title>目录</title><link rel="stylesheet" type="text/css" href="styles.css"/></head>
<body><nav epub:type="toc" xmlns:epub="http://www.idpf.org/2007/ops"><h1>目录</h1><ol>{nav_items}</ol></nav></body></html>'''
    ncx_items = render_ncx_nodes(toc, [0])
    ncx = f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN"
 "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
<head><meta name="dtb:uid" content="{identifier}"/></head>
<docTitle><text>{html.escape(metadata.title)}</text></docTitle>
<navMap>{ncx_items}</navMap></ncx>'''
    creator = (
        f"<dc:creator>{html.escape(metadata.author)}</dc:creator>"
        if metadata.author
        else ""
    )
    safe_url = safe_external_url(metadata.source_url)
    source = (
        f"<dc:source>{html.escape(safe_url)}</dc:source>"
        if safe_url
        else ""
    )
    description = (
        f"<dc:description>{html.escape(metadata.description)}</dc:description>"
        if metadata.description
        else ""
    )
    normalized_status = normalize_completion_status(metadata.status)
    status_meta = (
        f'<meta name="studio:status" content="{html.escape(normalized_status, quote=True)}"/>'
        if normalized_status != "unknown"
        else ""
    )
    opf = f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="bookid">{identifier}</dc:identifier><dc:title>{html.escape(metadata.title)}</dc:title>{creator}<dc:language>zh</dc:language>{source}{description}{status_meta}</metadata>
<manifest>{''.join(manifest)}</manifest><spine toc="ncx">{''.join(spine)}</spine></package>'''
    if isinstance(path, Path):
        path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", '''<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>''')
        archive.writestr("OEBPS/content.opf", opf)
        archive.writestr("OEBPS/nav.xhtml", nav)
        archive.writestr("OEBPS/toc.ncx", ncx)
        archive.writestr("OEBPS/styles.css", EPUB_CSS)
        for filename, contents in files:
            archive.writestr(filename, contents)


def normalize_manual_title(title: str) -> str:
    """Normalize a human-edited hierarchy while preserving named sections."""
    title = re.sub(r"\s*(?:→|＞|>)\s*", " · ", title.strip())
    segments = [segment.strip() for segment in re.split(r"\s+·\s+", title) if segment.strip()]
    if not segments:
        raise RuntimeError("分章方案中的标题不能为空。")
    return " · ".join(normalize_chapter_title_spacing(segment) for segment in segments)


def write_chapter_source_cache(
    path: Path,
    metadata: BookMetadata,
    chapters: list[tuple[str, str]],
    cleanup_candidates: Iterable[CleanupCandidate] = (),
    manual_links: Iterable[str] = (),
    base_cache_name: str = "",
) -> None:
    """Persist downloaded text so a title-only review can resume offline."""
    payload = {
        "format": "novel-archiver-chapter-source-v4",
        "metadata": {
            "title": metadata.title,
            "author": metadata.author,
            "description": metadata.description,
            "source_url": metadata.source_url,
            "status": normalize_completion_status(metadata.status),
        },
        "chapters": [
            {"title": title, "body": body}
            for title, body in chapters
        ],
        "cleanup_candidates": [
            {
                "key": candidate.key,
                "text": candidate.text,
                "reason": candidate.reason,
                "occurrences": candidate.occurrences,
            }
            for candidate in cleanup_candidates
        ],
        "manual_links": list(manual_links),
        "base_cache": base_cache_name,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def read_chapter_source_cache(
    path: Path,
) -> tuple[BookMetadata, list[tuple[str, str]], list[CleanupCandidate]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"无法读取正文缓存 {path}：{error}") from error
    if not isinstance(payload, dict) or payload.get("format") not in {
        "novel-archiver-chapter-source-v1",
        "novel-archiver-chapter-source-v2",
        "novel-archiver-chapter-source-v3",
        "novel-archiver-chapter-source-v4",
    }:
        raise RuntimeError(f"正文缓存格式不正确：{path}")
    if payload.get("format") in {
        "novel-archiver-chapter-source-v2",
        "novel-archiver-chapter-source-v3",
        "novel-archiver-chapter-source-v4",
    }:
        raw_metadata = payload.get("metadata")
        if not isinstance(raw_metadata, dict):
            raise RuntimeError(f"正文缓存缺少书籍信息：{path}")
        metadata = BookMetadata(
            title=str(raw_metadata.get("title", "")).strip(),
            author=str(raw_metadata.get("author", "")).strip(),
            description=str(raw_metadata.get("description", "")).strip(),
            source_url=str(raw_metadata.get("source_url", "")).strip(),
            status=normalize_completion_status(str(raw_metadata.get("status", ""))),
        )
    else:
        metadata = BookMetadata(title=str(payload.get("book_title", "")).strip())
    raw_chapters = payload.get("chapters")
    if not metadata.title or not isinstance(raw_chapters, list):
        raise RuntimeError(f"正文缓存缺少书名或章节：{path}")
    chapters: list[tuple[str, str]] = []
    for item in raw_chapters:
        if not isinstance(item, dict):
            raise RuntimeError(f"正文缓存含有无效章节：{path}")
        title = str(item.get("title", "")).strip()
        body = str(item.get("body", "")).strip()
        if not title or not body:
            raise RuntimeError(f"正文缓存含有空标题或空正文：{path}")
        chapters.append((title, body))
    cleanup_candidates: list[CleanupCandidate] = []
    if payload.get("format") in {
        "novel-archiver-chapter-source-v3",
        "novel-archiver-chapter-source-v4",
    }:
        raw_candidates = payload.get("cleanup_candidates", [])
        if not isinstance(raw_candidates, list):
            raise RuntimeError(f"正文缓存中的清理校对信息无效：{path}")
        for item in raw_candidates:
            if not isinstance(item, dict):
                raise RuntimeError(f"正文缓存中的清理项无效：{path}")
            key = str(item.get("key", "")).strip()
            text = str(item.get("text", ""))
            reason = str(item.get("reason", "")).strip()
            try:
                occurrences = max(1, int(item.get("occurrences", 1)))
            except (TypeError, ValueError):
                occurrences = 1
            if not re.fullmatch(r"[0-9a-f]{16}", key) or not text.strip() or not reason:
                raise RuntimeError(f"正文缓存中的清理项不完整：{path}")
            cleanup_candidates.append(
                CleanupCandidate(key, text, reason, occurrences)
            )
    return metadata, chapters, cleanup_candidates


def normalize_manual_link(value: str) -> str:
    """Validate and canonicalize a user-supplied replacement chapter URL."""
    url = value.strip()
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise RuntimeError(f"补抓链接不是有效的 HTTP/HTTPS 网址：{value}")
    return canonical_url(url)


def read_cache_manual_link_state(path: Path) -> tuple[list[str], str]:
    """Read v4 link-refresh state without changing the cache read API."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"无法读取正文缓存 {path}：{error}") from error
    if not isinstance(payload, dict):
        raise RuntimeError(f"正文缓存格式不正确：{path}")
    raw_links = payload.get("manual_links", [])
    base_cache = str(payload.get("base_cache", "")).strip()
    if not isinstance(raw_links, list):
        raise RuntimeError(f"正文缓存中的补抓链接状态无效：{path}")
    links = [normalize_manual_link(str(value)) for value in raw_links if str(value).strip()]
    if base_cache and Path(base_cache).name != base_cache:
        raise RuntimeError(f"正文缓存中的原始缓存文件名无效：{path}")
    return list(dict.fromkeys(links)), base_cache


def parse_manual_link_page(
    url: str,
    timeout: int,
    retries: int,
) -> tuple[list[tuple[str, str]], list[CleanupCandidate], str]:
    """Download one user-corrected page and run the normal chapter parser."""
    page_html = fetch(url, timeout, retries)
    page = PageParser()
    page.feed(page_html)
    cleaned_page = analyze_clean_text(
        page.readable_text,
        preserve_cleanup_markers=True,
    )
    content = cleaned_page.text
    if len(content) < 30:
        raise RuntimeError(f"补抓网页正文过短：{url}")
    link_text = page.title or url
    installment = parse_installment_link(link_text)
    fallback_title = normalized_link_chapter_title(link_text)
    parts = split_chapters(fallback_title, content)
    parts = attach_unassigned_control_markers(content, parts)
    declared_title = preferred_declared_chapter_title(
        fallback_title,
        page.title,
        parts,
    )
    parts = reconcile_chapter_ranges(
        declared_title,
        parts,
        allow_declared_gap_filling=True,
    )
    parts = qualify_numbered_special_series(link_text, parts)
    distinct_special_phases = bool(
        len(parts) >= 2
        and all(
            re.fullmatch(r"(?:上|中|下)篇", chapter_title)
            for chapter_title, _ in parts
        )
    )
    merged_special_page = bool(
        is_special_installment(link_text)
        and not distinct_special_phases
        and not is_numbered_chapter_sequence(parts)
        and not is_distinct_numbered_special_series(parts)
    )
    if merged_special_page:
        parts = [merge_special_page(link_text, parts, page.title)]
    parts = align_installment_chapters(
        None if merged_special_page else installment,
        parts,
    )
    if installment and installment.series_path:
        parent = " · ".join(
            normalize_ordinal_numbers(label)
            for label in installment.series_path
        )
        parts = [
            (
                title
                if has_hierarchy_prefix(title, parent)
                else f"{parent} · {title}",
                body,
            )
            for title, body in parts
        ]
    candidates = {item.key: item for item in cleaned_page.cleanup_candidates}
    parts = [
        (normalize_chapter_title_spacing(title), mark_forum_edits(body, candidates))
        for title, body in parts
    ]
    return parts, list(candidates.values()), page.title or url


def insert_manual_link_chapter(
    chapters: list[tuple[str, str]],
    chapter: tuple[str, str],
) -> None:
    """Insert a corrected page near matching numbered siblings, stably."""
    title, _ = chapter
    path = explicit_hierarchy_path(title) or toc_path(title)
    parent_key = tuple(canonical_heading(label) for label in path[:-1])
    span = chapter_span(path[-1] if path else title)
    if not span:
        chapters.append(chapter)
        return
    siblings: list[tuple[int, int]] = []
    for index, (candidate_title, _) in enumerate(chapters):
        candidate_path = explicit_hierarchy_path(candidate_title) or toc_path(
            candidate_title
        )
        candidate_parent = tuple(
            canonical_heading(label) for label in candidate_path[:-1]
        )
        candidate_span = chapter_span(
            candidate_path[-1] if candidate_path else candidate_title
        )
        if candidate_parent == parent_key and candidate_span:
            siblings.append((index, candidate_span[0]))
    if not siblings:
        chapters.append(chapter)
        return
    insert_at = next(
        (index for index, number in siblings if number > span[0]),
        siblings[-1][0] + 1,
    )
    chapters.insert(insert_at, chapter)


def refresh_cache_from_manual_links(
    cache_path: Path,
    metadata: BookMetadata,
    requested_links: list[str],
    timeout: int,
    retries: int,
    delay: float,
) -> tuple[
    list[tuple[str, str]],
    list[CleanupCandidate],
    bool,
    list[str],
]:
    """Rebuild a cache from its original snapshot plus corrected page URLs."""
    requested_links = list(
        dict.fromkeys(normalize_manual_link(url) for url in requested_links)
    )
    applied_links, base_cache_name = read_cache_manual_link_state(cache_path)
    current_metadata, current_chapters, current_cleanup = read_chapter_source_cache(
        cache_path
    )
    if requested_links == applied_links:
        return current_chapters, current_cleanup, False, []

    if base_cache_name:
        base_cache_path = cache_path.parent / base_cache_name
        if not base_cache_path.is_file():
            raise RuntimeError(f"补链前原始正文缓存不存在：{base_cache_path}")
    else:
        base_cache_path = cache_path.with_name(
            cache_path.stem + ".补链前正文缓存.json"
        )
        if base_cache_path.exists():
            timestamp = time.strftime("%Y%m%d-%H%M%S")
            base_cache_path = cache_path.with_name(
                cache_path.stem + f".补链前正文缓存-{timestamp}.json"
            )
        shutil.copy2(cache_path, base_cache_path)

    base_metadata, base_chapters, base_cleanup = read_chapter_source_cache(
        base_cache_path
    )
    rebuilt = list(base_chapters)
    cleanup_map: dict[str, CleanupCandidate] = {}
    merge_cleanup_candidates(cleanup_map, base_cleanup)
    reports: list[str] = []
    if not requested_links and applied_links:
        reports.append(
            "✓ 已移除所有人工补抓链接，并从补链前原始缓存恢复章节树。"
        )
    for index, url in enumerate(requested_links, 1):
        print(f"[补抓 {index}/{len(requested_links)}] {url}")
        page_chapters, candidates, page_title = parse_manual_link_page(
            url,
            timeout,
            retries,
        )
        before = {
            (canonical_heading(title), hashlib.sha256(body.encode("utf-8")).hexdigest())
            for title, body in rebuilt
        }
        for chapter in page_chapters:
            insert_manual_link_chapter(rebuilt, chapter)
        rebuilt = reconcile_cross_page_overlaps(rebuilt)
        rebuilt, _ = deduplicate_overlapping_chapters(rebuilt)
        after = {
            (canonical_heading(title), hashlib.sha256(body.encode("utf-8")).hexdigest())
            for title, body in rebuilt
        }
        changed = len(after - before)
        reports.append(
            f"✓ 已按人工链接补抓“{page_title}”："
            f"识别 {len(page_chapters)} 项，正文缓存新增或替换 {changed} 项。"
        )
        merge_cleanup_candidates(cleanup_map, candidates)
        if index < len(requested_links):
            time.sleep(delay)

    rebuilt = [
        (normalize_chapter_title_spacing(title), body)
        for title, body in rebuilt
    ]
    write_chapter_source_cache(
        cache_path,
        metadata if metadata.title else (base_metadata or current_metadata),
        rebuilt,
        cleanup_map.values(),
        requested_links,
        base_cache_path.name,
    )
    return rebuilt, list(cleanup_map.values()), True, reports


def manual_link_section_lines(manual_links: Iterable[str] = ()) -> list[str]:
    items = list(dict.fromkeys(manual_links))
    return [
        MANUAL_LINK_SECTION_START,
        "# 目录链接指向错误时，把正确网址粘贴到下面；多个网址每行一个。",
        "# 例：<<<补抓链接：https://books.example.org/chapter>>>",
        *[f"<<<补抓链接：{url}>>>" for url in items],
        *([] if items else ["<<<补抓链接：>>>"]),
        MANUAL_LINK_SECTION_END,
    ]


def merge_operation_section_lines(
    operations: Iterable[object] = (),
) -> list[str]:
    lines = [
        MERGE_SECTION_START,
        "# 本区由 P 合并/S 拆分/U 撤销自动维护；序号均指操作当时的预览位置。",
    ]
    for operation in operations:
        if isinstance(operation, MergeOperation):
            payload_data = {
                "positions": list(operation.positions),
                "title": operation.title,
                "renumber": operation.renumber,
            }
            marker = "合并操作"
        elif isinstance(operation, SplitOperation):
            payload_data = {
                "position": operation.position,
                "titles": list(operation.titles),
                "source_title": operation.source_title,
            }
            marker = "拆分操作"
        else:
            raise RuntimeError("分章方案含有未知的交互操作。")
        payload = json.dumps(
            payload_data,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        lines.append(f"<<<{marker}：{payload}>>>")
    lines.append(MERGE_SECTION_END)
    return lines


def read_merge_operations(path: Path) -> list[object]:
    """Read replayable P/S operations without changing the legacy plan API."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f"无法读取分章方案 {path}：{error}") from error
    operations: list[object] = []
    for line in lines:
        stripped = line.strip()
        merge_match = REVIEW_MERGE_RE.fullmatch(stripped)
        split_match = REVIEW_SPLIT_RE.fullmatch(stripped)
        if not merge_match and not split_match:
            continue
        try:
            payload = json.loads((merge_match or split_match).group("data"))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise RuntimeError(f"分章方案中的交互操作无效：{line}") from error
        if merge_match:
            try:
                positions = tuple(int(value) for value in payload["positions"])
                title = normalize_manual_title(str(payload["title"]))
                renumber = bool(payload.get("renumber", True))
            except (KeyError, TypeError, ValueError) as error:
                raise RuntimeError(f"分章方案中的合并操作无效：{line}") from error
            if len(positions) < 2 or any(position < 1 for position in positions):
                raise RuntimeError(f"合并操作至少需要两个有效序号：{line}")
            operations.append(MergeOperation(positions, title, renumber))
        else:
            try:
                position = int(payload["position"])
                titles = tuple(
                    normalize_manual_title(str(value))
                    for value in payload["titles"]
                )
                source_title = str(payload.get("source_title", "")).strip()
            except (KeyError, TypeError, ValueError) as error:
                raise RuntimeError(f"分章方案中的拆分操作无效：{line}") from error
            if position < 1 or len(titles) < 2:
                raise RuntimeError(f"拆分操作至少需要两个新章节：{line}")
            operations.append(SplitOperation(position, titles, source_title))
    return operations


def update_merge_operation_section(
    path: Path,
    operations: Iterable[object],
) -> None:
    """Refresh only the replayable merge block, preserving manual edits."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f"无法更新分章方案 {path}：{error}") from error
    retained: list[str] = []
    skipping = False
    for line in lines:
        if line.strip() == MERGE_SECTION_START:
            skipping = True
            continue
        if skipping and line.strip() == MERGE_SECTION_END:
            skipping = False
            continue
        if not skipping:
            retained.append(line)
    insert_at = next(
        (
            index
            for index, line in enumerate(retained)
            if line.strip() in {RANGE_SUGGESTION_START, "# ---------- 最终章节及顺序 ----------"}
        ),
        len(retained),
    )
    block = merge_operation_section_lines(operations)
    retained[insert_at:insert_at] = [*block, ""]
    path.write_text("\n".join(retained).rstrip() + "\n", encoding="utf-8")


def ensure_manual_link_section(
    path: Path,
    manual_links: Iterable[str] = (),
) -> bool:
    """Upgrade a pre-feature plan without disturbing its manual chapter edits."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f"无法升级分章方案 {path}：{error}") from error
    if any(
        line.strip() == MANUAL_LINK_SECTION_START
        or REVIEW_MANUAL_LINK_RE.fullmatch(line.strip())
        for line in lines
    ):
        return False
    insert_at = next(
        (
            index + 1
            for index, line in enumerate(lines)
            if REVIEW_CACHE_RE.fullmatch(line.strip())
        ),
        next(
            (
                index
                for index, line in enumerate(lines)
                if line.strip() == "# ---------- 疑似无效内容校对 ----------"
            ),
            len(lines),
        ),
    )
    lines[insert_at:insert_at] = ["", *manual_link_section_lines(manual_links), ""]
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return True


def write_chapter_plan(
    path: Path,
    metadata: BookMetadata,
    source_cache: Path,
    chapter_titles: list[str],
    cleanup_candidates: Iterable[CleanupCandidate] = (),
    cleanup_decisions: dict[str, str] | None = None,
    source_chapters: list[tuple[str, str]] | None = None,
    review_reports: Iterable[str] = (),
    manual_links: Iterable[str] = (),
    merge_operations: Iterable[object] = (),
) -> None:
    choices = cleanup_decisions or {}
    manual_link_items = list(dict.fromkeys(manual_links))
    cleanup_lines: list[str] = []
    for candidate in cleanup_candidates:
        action = choices.get(candidate.key, "删除")
        preview = candidate.text[:240] + ("…" if len(candidate.text) > 240 else "")
        cleanup_lines.append(
            f"<<<清理项 {candidate.key}：{action}>>> "
            f"[{candidate.reason}；出现 {candidate.occurrences} 次] {preview}"
        )
    correction_lines = [
        f"# {line}"
        for report in review_reports
        if "【已自动修正】" in report
        for line in report.splitlines()
    ]
    lines = [
        "# 书籍信息与分章方案（UTF-8）：可修改书名、作者、来源网址、简介和章节标题。",
        "# 简介只写在“简介开始/结束”之间；不要把简介或其他正文写入章节标题区。",
        "# 【稳定编号提示】001 | 标题：保留并改名原第001段；移动整行即可调整成书顺序。",
        "# 【同段拆章提示】065.1 | 标题、065.2 | 标题：都从原第065段内自动定位新章。",
        "# 小数编号只负责定位原正文段，不是最终章序；后续066等编号不需要跟着修改。",
        "# 新增漏识别章节时，另起一行只写正确标题（不加编号），脚本会到原文中自动定位。",
        "# 多级目录写成：第1部 · 第3章 · 上；也可使用 > 或 →。",
        "# 清理项默认“删除”；若误识别，把该项尖括号内的“删除”改成“保留”。",
        f"<<<书名：{metadata.title}>>>",
        f"<<<作者：{metadata.author}>>>",
        f"<<<来源网址：{metadata.source_url}>>>",
        f"<<<完结状态：{completion_status_label(metadata.status)}>>>",
        REVIEW_DESCRIPTION_START,
        metadata.description,
        REVIEW_DESCRIPTION_END,
        f"<<<正文缓存：{source_cache.name}>>>",
        "",
        *manual_link_section_lines(manual_link_items),
        "",
        *merge_operation_section_lines(merge_operations),
        "",
        "# ---------- 疑似无效内容校对 ----------",
        *cleanup_lines,
        "",
        *(
            [
                "# ---------- 自动修改记录 ----------",
                *correction_lines,
                "# ---------- 自动修改记录结束 ----------",
                "",
            ]
            if correction_lines else []
        ),
        *range_suggestion_comment_lines(source_chapters or []),
        "",
        "# ---------- 最终章节及顺序 ----------",
        *[
            f"{index:03d} | {normalize_manual_title(title)}"
            for index, title in enumerate(chapter_titles, 1)
        ],
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def read_chapter_plan(
    path: Path,
) -> tuple[BookMetadata, str, list[ManualChapterRequest], dict[str, str], list[str]]:
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f"无法读取分章方案 {path}：{error}") from error
    book_title = ""
    author = ""
    source_url = ""
    status = "unknown"
    description_lines: list[str] = []
    reading_description = False
    cache_name = ""
    requests: list[ManualChapterRequest] = []
    cleanup_decisions: dict[str, str] = {}
    manual_links: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped == REVIEW_DESCRIPTION_START:
            reading_description = True
            continue
        if stripped == REVIEW_DESCRIPTION_END:
            reading_description = False
            continue
        if reading_description:
            description_lines.append(line.rstrip())
            continue
        if not stripped or stripped.startswith("#"):
            continue
        book_match = REVIEW_BOOK_RE.fullmatch(stripped)
        if book_match:
            book_title = re.sub(r"\s+", " ", book_match.group("title")).strip()
            continue
        author_match = REVIEW_AUTHOR_RE.fullmatch(stripped)
        if author_match:
            author = re.sub(r"\s+", " ", author_match.group("author")).strip()
            continue
        source_match = REVIEW_SOURCE_RE.fullmatch(stripped)
        if source_match:
            source_url = source_match.group("source").strip()
            continue
        status_match = REVIEW_STATUS_RE.fullmatch(stripped)
        if status_match:
            status = normalize_completion_status(status_match.group("status"))
            continue
        cache_match = REVIEW_CACHE_RE.fullmatch(stripped)
        if cache_match:
            cache_name = cache_match.group("name").strip()
            continue
        manual_link_match = REVIEW_MANUAL_LINK_RE.fullmatch(stripped)
        if manual_link_match:
            raw_url = manual_link_match.group("url").strip()
            if raw_url:
                manual_links.append(normalize_manual_link(raw_url))
            continue
        cleanup_match = REVIEW_CLEANUP_RE.match(stripped)
        if cleanup_match:
            cleanup_decisions[cleanup_match.group("key")] = cleanup_match.group("action")
            continue
        if REVIEW_MERGE_RE.fullmatch(stripped) or REVIEW_SPLIT_RE.fullmatch(stripped):
            # Replayed separately by read_merge_operations().
            continue
        numbered = re.match(
            r"^\s*(?P<number>\d{1,4})(?:\.(?P<subindex>\d{1,3}))?"
            r"\s*[|｜]\s*(?P<title>.+)$",
            stripped,
        )
        legacy_numbered = None if numbered else re.match(
            r"^\s*(?P<number>\d{1,4})\s*[、.]\s*(?P<title>.+)$",
            stripped,
        )
        if numbered or legacy_numbered:
            numbered = numbered or legacy_numbered
            source_hint = int(numbered.group("number")) - 1
            raw_subindex = numbered.groupdict().get("subindex")
            source_subindex = int(raw_subindex) if raw_subindex else None
            if raw_subindex and source_subindex == 0:
                raise RuntimeError("同段拆章编号必须从 .1 开始，不能使用 .0。")
            chapter_title = numbered.group("title")
        else:
            source_hint = None
            source_subindex = None
            chapter_title = stripped
        requests.append(
            ManualChapterRequest(
                normalize_manual_title(chapter_title),
                source_hint,
                source_subindex,
            )
        )
    if not book_title:
        raise RuntimeError("分章方案缺少 <<<书名：...>>>。")
    if reading_description:
        raise RuntimeError("分章方案中的简介缺少 <<<简介结束>>>。")
    if not cache_name or Path(cache_name).name != cache_name:
        raise RuntimeError("分章方案缺少有效的 <<<正文缓存：文件名>>>。")
    if not requests:
        raise RuntimeError("分章方案中没有章节标题。")
    return (
        BookMetadata(
            title=book_title,
            author=author,
            description="\n".join(description_lines).strip(),
            source_url=source_url,
            status=status,
        ),
        cache_name,
        requests,
        cleanup_decisions,
        list(dict.fromkeys(manual_links)),
    )


def canonical_heading(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = normalize_ordinal_numbers(text)

    def parenthetical_ordinal(match: re.Match[str]) -> str:
        return f"第{number_token_value(match.group('number'))}章"

    text = re.sub(
        r"^[（(]\s*(?P<number>[0-9一二三四五六七八九十百千两〇零]+)\s*[）)]",
        parenthetical_ordinal,
        text,
    )
    return re.sub(r"[^0-9a-zA-Z\u3400-\u9fff]+", "", text).lower()


def title_match_score(desired_title: str, candidate_title: str) -> int:
    desired_path = explicit_hierarchy_path(desired_title) or toc_path(desired_title)
    desired_full = canonical_heading(desired_title)
    desired_leaf = canonical_heading(desired_path[-1])
    candidate = canonical_heading(candidate_title)
    if not candidate:
        return 0
    if candidate == desired_full:
        return 130
    if candidate == desired_leaf:
        return 125
    if len(desired_full) >= 3 and (
        candidate.startswith(desired_full) or desired_full.startswith(candidate)
    ):
        return 112
    if len(desired_leaf) >= 3 and (
        candidate.startswith(desired_leaf) or desired_leaf.startswith(candidate)
    ):
        return 105
    desired_span = chapter_span(desired_path[-1])
    candidate_span = chapter_span(candidate_title)
    if desired_span and candidate_span and desired_span == candidate_span:
        return 82
    if len(desired_leaf) >= 4 and desired_leaf in candidate:
        return 90
    return 0


@dataclass(frozen=True)
class ChapterLocationCandidate:
    position: int
    title: str
    consume_heading: bool
    kind: str
    source_index: int


def likely_body_heading(line: str) -> bool:
    visible = line[len(SUBHEADING_PREFIX):] if line.startswith(SUBHEADING_PREFIX) else line
    if len(visible) > 180:
        return False
    if line.startswith(SUBHEADING_PREFIX):
        return True
    return bool(
        numbered_leaf_heading(visible)
        or PUNCTUATED_NUMERIC_HEADING_RE.fullmatch(visible.strip())
        or BARE_NUMERIC_MARKER_RE.fullmatch(visible.strip())
        or PLAIN_NUMERIC_MARKER_RE.fullmatch(visible.strip())
        or PAREN_SPECIAL_SERIES_NUMBER_HEADING_RE.fullmatch(visible.strip())
        or PAREN_NUMERIC_HEADING_RE.fullmatch(visible.strip())
        or PART_ONLY_RE.fullmatch(visible.strip())
        or PART_INLINE_CHAPTER_RE.fullmatch(visible.strip())
        or MARKDOWN_HEADING_RE.fullmatch(visible.strip())
        or PREFATORY_CHAPTER_RE.match(visible.strip())
        or POSTSCRIPT_CHAPTER_RE.match(visible.strip())
        or ENDING_CHAPTER_RE.match(visible.strip())
        or TOC_ORDINAL_RE.search(visible)
        or re.match(
            r"^[（(]\s*[0-9０-９一二三四五六七八九十百千两〇零]{1,12}\s*[）)]",
            visible,
        )
    )


def locate_chapters_from_titles(
    source_chapters: list[tuple[str, str]],
    desired_titles: list[str] | list[ManualChapterRequest],
) -> tuple[list[tuple[str, str]], list[str]]:
    """Locate manual chapters with stable source IDs and bounded in-source splits."""
    requests = [
        item if isinstance(item, ManualChapterRequest) else ManualChapterRequest(item)
        for item in desired_titles
    ]
    units: list[str] = []
    automatic: list[ChapterLocationCandidate] = []
    candidates: list[ChapterLocationCandidate] = []
    for source_index, (title, body) in enumerate(source_chapters):
        boundary = ChapterLocationCandidate(
            len(units), title, False, "自动分章边界", source_index
        )
        automatic.append(boundary)
        candidates.append(boundary)
        for line in body.splitlines():
            visible = (
                line[len(SUBHEADING_PREFIX):]
                if line.startswith(SUBHEADING_PREFIX)
                else line
            )
            is_control = bool(
                CLEANUP_MARKER_RE.fullmatch(line.strip())
                or line.startswith(
                    (
                        AUTHOR_NOTE_RAW_PREFIX,
                        AUTHOR_NOTE_HEAD_PREFIX,
                        AUTHOR_NOTE_TAIL_PREFIX,
                    )
                )
            )
            if line.strip() and not is_control and len(visible) <= 180:
                heading_like = likely_body_heading(line)
                visible = (
                    line[len(SUBHEADING_PREFIX):]
                    if line.startswith(SUBHEADING_PREFIX)
                    else line
                )
                candidates.append(
                    ChapterLocationCandidate(
                        len(units),
                        visible,
                        True,
                        "正文标题" if heading_like else "正文可识别短行",
                        source_index,
                    )
                )
            units.append(line)
    if not units:
        raise RuntimeError("正文缓存为空，无法按标题定位。")

    source_starts = [anchor.position for anchor in automatic]
    source_ends = source_starts[1:] + [len(units)]

    def structural_split_candidate(
        source_index: int,
        subindex: int,
    ) -> ChapterLocationCandidate | None:
        """Infer a missing in-source heading from a strong paragraph boundary."""
        start = source_starts[source_index]
        end = source_ends[source_index]
        boundaries = [
            position
            for position in range(start + 1, end)
            if not units[position - 1].strip()
            and units[position].strip()
            and position not in used_positions
        ]
        if not boundaries:
            return None
        requested_count = max(
            (
                item.source_subindex or 0
                for item in requests
                if item.source_hint == source_index
            ),
            default=subindex,
        )
        declared_span = chapter_span(source_chapters[source_index][0])
        declared_count = (
            declared_span[1] - declared_span[0] + 1
            if declared_span and 1 < declared_span[1] - declared_span[0] + 1 <= 12
            else 0
        )
        segment_count = max(2, requested_count, declared_count)
        target_ratio = (subindex - 1) / segment_count
        weights = [len(re.sub(r"\s+", "", line)) for line in units[start:end]]
        total_weight = sum(weights)
        if total_weight < 2:
            return None
        ranked: list[tuple[float, int]] = []
        for position in boundaries:
            left_weight = sum(weights[: position - start])
            ratio = left_weight / total_weight
            ranked.append((abs(ratio - target_ratio), position))
        distance, position = min(ranked)
        if distance > 0.28:
            return None
        return ChapterLocationCandidate(
            position,
            units[position].strip()[:180],
            False,
            "段内空行结构边界",
            source_index,
        )

    chosen: list[ChapterLocationCandidate] = []
    confidences: list[str] = []
    reports: list[str] = []
    same_count = len(requests) == len(source_chapters)
    used_positions: set[int] = set()
    used_base_hints: set[int] = set()
    used_locators: set[tuple[int, int | None]] = set()
    for index, request in enumerate(requests):
        desired = request.title
        if request.source_hint is not None:
            if not 0 <= request.source_hint < len(automatic):
                raise RuntimeError(
                    f"“{desired}”的稳定编号 {request.source_hint + 1:03d} 超出正文缓存范围。"
                )
            locator = (request.source_hint, request.source_subindex)
            if locator in used_locators:
                raise RuntimeError(
                    f"稳定定位编号 {request.source_hint + 1:03d}"
                    f"{'.' + str(request.source_subindex) if request.source_subindex else ''} 被重复使用。"
                )
            used_locators.add(locator)
            if request.source_subindex is None:
                if request.source_hint in used_base_hints:
                    raise RuntimeError(
                        f"原第 {request.source_hint + 1:03d} 段的整数稳定编号被重复使用；"
                        "拆分同一段时请使用 .1、.2 等小数定位编号。"
                    )
                candidate = automatic[request.source_hint]
                score = title_match_score(desired, candidate.title)
                confidence = "稳定编号" if score < 82 else ("高" if score >= 105 else "中")
                used_base_hints.add(request.source_hint)
            else:
                available = [
                    (title_match_score(desired, item.title), item)
                    for item in candidates
                    if item.source_index == request.source_hint
                    and item.consume_heading
                    and item.position not in used_positions
                ]
                available = [
                    (value, item) for value, item in available if value >= 82
                ]
                if available:
                    score, candidate = max(
                        available,
                        key=lambda item: (item[0], -item[1].position),
                    )
                    confidence = "高" if score >= 105 else "中"
                elif request.source_subindex == 1:
                    candidate = automatic[request.source_hint]
                    score = title_match_score(desired, candidate.title)
                    confidence = "段首推定"
                else:
                    structural = structural_split_candidate(
                        request.source_hint,
                        request.source_subindex,
                    )
                    if structural and structural.position not in used_positions:
                        candidate = structural
                        score = 0
                        confidence = "结构边界推定"
                    else:
                        nearby = [
                            item.title
                            for item in candidates
                            if item.source_index == request.source_hint
                            and item.consume_heading
                            and likely_body_heading(item.title)
                        ][:5]
                        nearby_text = (
                            "；该段可识别标题：" + "｜".join(nearby)
                            if nearby else "；该段没有可可靠识别的标题或段间空行边界"
                        )
                        raise RuntimeError(
                            f"无法在原第 {request.source_hint + 1:03d} 段内定位拆分项“{desired}”"
                            f"{nearby_text}。请核对标题文字，不要填写正文定位标记。"
                        )
        elif same_count:
            positional = automatic[index]
            positional_score = title_match_score(desired, positional.title)
            if positional_score >= 82:
                candidate = positional
                score = positional_score
                confidence = "高" if score >= 105 else "中"
            else:
                available = [
                    (title_match_score(desired, item.title), item)
                    for item in candidates
                    if item.position not in used_positions
                ]
                available = [(value, item) for value, item in available if value >= 82]
                if available:
                    score, candidate = max(
                        available,
                        key=lambda item: (
                            item[0],
                            -item[1].position,
                            item[1].kind == "自动分章边界",
                        ),
                    )
                    confidence = "高" if score >= 105 else "中"
                else:
                    candidate = positional
                    score = 0
                    confidence = "按顺序推定"
        else:
            available = [
                (title_match_score(desired, candidate.title), candidate)
                for candidate in candidates
                if candidate.position not in used_positions
            ]
            available = [(score, candidate) for score, candidate in available if score >= 82]
            if not available:
                if index == 0 and not chosen:
                    score, candidate = 0, automatic[0]
                    confidence = "起点推定"
                else:
                    raise RuntimeError(
                        f"无法在正文中定位第 {index + 1} 项“{desired}”。"
                        "请把该行写得更接近网页中实际可见的章节标题后重试。"
                    )
            else:
                score, candidate = max(
                    available,
                    key=lambda item: (item[0], -item[1].position, item[1].kind == "自动分章边界"),
                )
                confidence = "高" if score >= 105 else "中"
        if candidate.position in used_positions:
            raise RuntimeError(
                f"“{desired}”与另一章节定位到了同一正文边界；"
                "请保留原稳定编号，或把新增标题写得更接近网页中的实际标题。"
            )
        chosen.append(candidate)
        confidences.append(confidence)
        used_positions.add(candidate.position)

    selected_sources = {anchor.source_index for anchor in chosen}
    missing_sources = [
        index + 1
        for index in range(len(source_chapters))
        if index not in selected_sources
    ]
    coverage_warning = ""
    if missing_sources:
        missing_text = "、".join(f"{number:03d}" for number in missing_sources)
        coverage_warning = (
            f"⛔ 正文覆盖检查：原正文段 {missing_text} 未纳入最终方案。"
            "请恢复相应稳定编号；若确认是需要舍弃的整段，可在最终确认时明确放行。"
        )

    anchors_by_source: dict[int, list[ChapterLocationCandidate]] = {}
    for anchor in chosen:
        anchors_by_source.setdefault(anchor.source_index, []).append(anchor)
    for anchors in anchors_by_source.values():
        anchors.sort(key=lambda item: item.position)

    located: list[tuple[str, str]] = []
    for output_index, (request, anchor, confidence) in enumerate(
        zip(requests, chosen, confidences), 1
    ):
        desired = request.title
        source_anchors = anchors_by_source[anchor.source_index]
        source_order = source_anchors.index(anchor)
        source_start = source_starts[anchor.source_index]
        next_anchor = (
            source_anchors[source_order + 1]
            if source_order + 1 < len(source_anchors)
            else None
        )
        end = next_anchor.position if next_anchor else source_ends[anchor.source_index]
        if source_order == 0 and anchor.consume_heading:
            body_lines = units[source_start:anchor.position] + units[anchor.position + 1:end]
        else:
            start = anchor.position + (1 if anchor.consume_heading else 0)
            body_lines = units[start:end]
        while body_lines and not body_lines[0].strip():
            body_lines.pop(0)
        while body_lines and not body_lines[-1].strip():
            body_lines.pop()
        body = "\n".join(body_lines).strip()
        if len(re.sub(r"\s+", "", body)) < 2:
            raise RuntimeError(f"“{desired}”已定位，但定位区间内没有正文。")
        located.append((desired, body))
        locator_label = (
            f"{request.source_hint + 1:03d}"
            f"{'.' + str(request.source_subindex) if request.source_subindex else ''}"
            if request.source_hint is not None
            else "新增"
        )
        compact_lines = [re.sub(r"\s+", " ", line).strip() for line in body.splitlines() if line.strip()]
        opening = compact_lines[0][:55] if compact_lines else "（空）"
        ending = compact_lines[-1][-55:] if compact_lines else "（空）"
        reports.append(
            f"{output_index:03d} 〔{confidence}；源{locator_label}〕{desired}"
            f" ← {anchor.kind}：{anchor.title}\n"
            f"    开头：{opening}\n"
            f"    结尾：{ending}"
        )
    if coverage_warning:
        reports.append(coverage_warning)
    else:
        reports.append(
            f"✓ 正文覆盖检查：已覆盖 {len(selected_sources)}/{len(source_chapters)} 个原正文段；"
            f"{len(chosen)} 个章节定位边界互不重复。"
        )
    return located, reports


def text_display_width(text: str) -> int:
    """Return terminal columns, counting Chinese/full-width glyphs as two."""
    width = 0
    for character in text:
        if unicodedata.combining(character):
            continue
        width += 2 if unicodedata.east_asian_width(character) in {"W", "F"} else 1
    return width


def visible_body_character_count(body: str) -> int:
    """Count exported text without internal control-marker names."""
    visible = body
    for marker in (
        SUBHEADING_PREFIX,
        AUTHOR_NOTE_RAW_PREFIX,
        AUTHOR_NOTE_HEAD_PREFIX,
        AUTHOR_NOTE_TAIL_PREFIX,
    ):
        visible = visible.replace(marker, "")
    visible = "\n".join(
        "" if CLEANUP_MARKER_RE.fullmatch(line.strip()) else line
        for line in visible.splitlines()
    )
    return len(re.sub(r"\s+", "", visible))


def chapter_preview_lines(chapters: list[tuple[str, str]]) -> list[str]:
    """Return an aligned sequential tree with leaf indices and body sizes."""
    paths = chapter_toc_paths(chapters)
    body_sizes = [visible_body_character_count(body) for _, body in chapters]
    leaf_prefixes = [
        f"{'  ' * (len(path) - 1)}{path[-1]}"
        for path in paths
    ]
    leaf_column_width = max(
        (text_display_width(prefix) for prefix in leaf_prefixes),
        default=0,
    )
    index_width = max(3, len(str(len(chapters))))
    body_size_width = max(
        (len(str(body_size)) for body_size in body_sizes),
        default=1,
    )
    previous_path: list[str] = []
    output: list[str] = []
    for index, (hierarchy_path, body_size, leaf_prefix) in enumerate(
        zip(paths, body_sizes, leaf_prefixes),
        1,
    ):
        common_depth = 0
        while (
            common_depth < len(previous_path)
            and common_depth < len(hierarchy_path)
            and previous_path[common_depth] == hierarchy_path[common_depth]
        ):
            common_depth += 1
        if common_depth == len(hierarchy_path):
            common_depth = max(0, len(hierarchy_path) - 1)
        for depth in range(common_depth, len(hierarchy_path)):
            label = hierarchy_path[depth]
            indent = "  " * depth
            if depth == len(hierarchy_path) - 1:
                padding = " " * (
                    leaf_column_width - text_display_width(leaf_prefix) + 2
                )
                output.append(
                    f"{leaf_prefix}{padding}"
                    f"〔{index:0{index_width}d}，正文 "
                    f"{body_size:>{body_size_width}} 字〕"
                )
            else:
                output.append(f"{indent}{label}")
        previous_path = hierarchy_path
    return output


def merge_phase_suffix(title: str) -> tuple[str, str]:
    """Remove a terminal 上/中/下 marker and return its internal heading."""
    wrapped = re.search(
        r"\s*[（(\[【]\s*(?P<phase>[上中下前后一二三四五六七八九十]+)\s*[）)\]】]\s*$",
        title,
    )
    if wrapped:
        return title[:wrapped.start()].rstrip(), wrapped.group("phase")
    named = re.search(r"\s*(?P<phase>上篇|中篇|下篇)\s*$", title)
    if named:
        return title[:named.start()].rstrip(), named.group("phase")
    return title.rstrip(), ""


def suggested_merged_chapter_title(
    chapters: list[tuple[str, str]],
    positions: tuple[int, ...],
) -> str:
    """Suggest one title, collapsing matching 上/中/下 leaf suffixes."""
    selected = [chapters[position - 1] for position in positions]
    paths = chapter_toc_paths(selected)
    parent = paths[0][:-1]
    leaves = [path[-1] for path in paths]
    bases: list[str] = []
    for leaf in leaves:
        ordinal = TOC_ORDINAL_RE.match(leaf)
        remainder = leaf[ordinal.end():].strip() if ordinal else leaf
        base, _ = merge_phase_suffix(remainder)
        bases.append(base.strip(" 　：:·—-"))
    first_leaf, _ = merge_phase_suffix(leaves[0])
    first_ordinal = TOC_ORDINAL_RE.match(leaves[0])
    if (
        first_ordinal
        and bases[0]
        and all(canonical_heading(base) == canonical_heading(bases[0]) for base in bases)
    ):
        number = chapter_span(leaves[0])
        leaf = (
            f"第{number[0]}{first_ordinal.group('unit')} {bases[0]}"
            if number
            else first_leaf
        )
    else:
        leaf = first_leaf
    return normalize_manual_title(" · ".join([*parent, leaf]))


def qualify_merged_chapter_title(
    entered_title: str,
    suggested_title: str,
) -> str:
    """Attach the selected chapter's parent when the user enters a leaf only."""
    custom = normalize_manual_title(entered_title)
    suggested_path = explicit_hierarchy_path(suggested_title) or toc_path(suggested_title)
    custom_path = explicit_hierarchy_path(custom)
    if suggested_path[:-1] and not custom_path:
        return normalize_manual_title(" · ".join([*suggested_path[:-1], custom]))
    return custom


def parse_merge_positions(values: Iterable[str]) -> tuple[int, ...]:
    """Parse `035-036`, `035 036`, commas, or repeated prompt lines."""
    positions: list[int] = []
    for value in values:
        for token in re.split(r"[\s,，、]+", value.strip()):
            if not token:
                continue
            range_match = re.fullmatch(r"(?P<start>\d{1,5})\s*[-~～至]\s*(?P<end>\d{1,5})", token)
            if range_match:
                start = int(range_match.group("start"))
                end = int(range_match.group("end"))
                if end < start or end - start > 1000:
                    raise RuntimeError(f"合并范围无效：{token}")
                positions.extend(range(start, end + 1))
            elif token.isdigit():
                positions.append(int(token))
            else:
                raise RuntimeError(f"无法识别的章节序号：{token}")
    normalized = tuple(sorted(set(positions)))
    if len(normalized) < 2:
        raise RuntimeError("一次合并至少需要两个章节序号。")
    if normalized != tuple(range(normalized[0], normalized[-1] + 1)):
        raise RuntimeError("默认只允许合并连续章节，请检查输入范围。")
    return normalized


def apply_merge_operation(
    chapters: list[tuple[str, str]],
    operation: MergeOperation,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Merge current preview positions and optionally renumber their branch."""
    positions = tuple(sorted(set(operation.positions)))
    if (
        len(positions) < 2
        or positions != tuple(range(positions[0], positions[-1] + 1))
        or positions[0] < 1
        or positions[-1] > len(chapters)
    ):
        raise RuntimeError(
            f"合并序号 {','.join(str(value) for value in positions)} "
            f"与当前 {len(chapters)} 个章节不匹配。"
        )
    start = positions[0] - 1
    finish = positions[-1]
    selected = chapters[start:finish]
    selected_paths = chapter_toc_paths(selected)
    parents = {tuple(path[:-1]) for path in selected_paths}
    if len(parents) != 1:
        raise RuntimeError("不能跨越不同分部或目录分支合并章节。")
    parent = next(iter(parents))
    body_lines: list[str] = []
    selected_titles: list[str] = []
    for (title, body), path in zip(selected, selected_paths):
        leaf = path[-1]
        selected_titles.append(leaf)
        _, phase = merge_phase_suffix(leaf)
        body_lines.append(SUBHEADING_PREFIX + (phase or leaf))
        body_lines.extend(body.rstrip().splitlines())
    merged_body = "\n".join(body_lines).strip()
    revised = [
        *chapters[:start],
        (normalize_manual_title(operation.title), merged_body),
        *chapters[finish:],
    ]
    reports = [
        f"✓ 【合并记录】第{positions[0]:03d}-{positions[-1]:03d}项 "
        f"【{' / '.join(selected_titles)}】 → 【{operation.title}】；"
        "各段正文已按原顺序完整保留。"
    ]
    if not operation.renumber:
        return revised, reports
    merged_path = explicit_hierarchy_path(operation.title) or toc_path(operation.title)
    merged_span = chapter_span(merged_path[-1])
    unit_match = TOC_ORDINAL_RE.match(merged_path[-1])
    if not merged_span or merged_span[0] != merged_span[1] or not unit_match:
        reports.append("⚠ 合并后标题没有单一数字章号，未自动重排后续章号。")
        return revised, reports
    next_number = merged_span[0] + 1
    for index in range(start + 1, len(revised)):
        title, body = revised[index]
        path = explicit_hierarchy_path(title) or toc_path(title)
        if tuple(path[:-1]) != parent:
            break
        span = chapter_span(path[-1])
        ordinal = TOC_ORDINAL_RE.match(path[-1])
        if not span or span[0] != span[1] or not ordinal:
            continue
        if ordinal.group("unit") != unit_match.group("unit"):
            continue
        new_title = replace_leaf_chapter_number(title, next_number)
        if new_title != title:
            reports.append(
                f"✓ 【因合并重排】{title} → {new_title}"
            )
            revised[index] = (new_title, body)
        next_number += 1
    return revised, reports


def suggested_split_chapter_titles(title: str, body: str) -> tuple[str, ...]:
    """Build range leaves, preferring real headings found inside the body."""
    path = explicit_hierarchy_path(title) or toc_path(title)
    parent = path[:-1]
    declared = chapter_span(path[-1])
    found: dict[int, str] = {}
    found_in_order: list[str] = []
    for line in body.splitlines():
        visible = (
            line[len(SUBHEADING_PREFIX):]
            if line.startswith(SUBHEADING_PREFIX)
            else line
        ).strip()
        if not visible or len(visible) > 180 or not likely_body_heading(visible):
            continue
        punctuated = PUNCTUATED_NUMERIC_HEADING_RE.fullmatch(visible)
        if punctuated:
            number = number_token_value(normalize_digits(punctuated.group("number")))
            leaf = normalize_manual_title(
                f"第{number}章 {punctuated.group('title').strip()}"
            )
            found.setdefault(number, leaf)
            found_in_order.append(leaf)
            continue
        marker = BARE_NUMERIC_MARKER_RE.fullmatch(visible)
        if marker:
            number = number_token_value(normalize_digits(marker.group("number")))
            leaf = f"第{number}章"
            found.setdefault(number, leaf)
            found_in_order.append(leaf)
            continue
        plain = PLAIN_NUMERIC_MARKER_RE.fullmatch(visible)
        if plain:
            number = number_token_value(normalize_digits(plain.group("number")))
            leaf = f"第{number}章"
            found.setdefault(number, leaf)
            found_in_order.append(leaf)
            continue
        span = chapter_span(visible)
        if span and span[0] == span[1]:
            leaf = normalize_manual_title(visible)
            found.setdefault(span[0], leaf)
            found_in_order.append(leaf)
    if declared and declared[1] > declared[0]:
        count = declared[1] - declared[0] + 1
        if count > 20:
            raise RuntimeError("一次交互拆分最多支持 20 个章节。")
        ordinal = TOC_ORDINAL_RE.search(path[-1])
        unit = ordinal.group("unit") if ordinal else "章"
        leaves = [
            found.get(number, f"第{number}{unit}")
            for number in range(declared[0], declared[1] + 1)
        ]
    else:
        leaves = list(dict.fromkeys(found_in_order))
        if len(leaves) < 2:
            raise RuntimeError(
                "该项既没有范围章号，正文内也没有至少两个可识别标题。"
            )
    return tuple(
        normalize_manual_title(" · ".join([*parent, leaf]))
        for leaf in leaves
    )


def apply_split_operation(
    chapters: list[tuple[str, str]],
    operation: SplitOperation,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Split one current preview item using body headings or safe blank boundaries."""
    if not 1 <= operation.position <= len(chapters):
        raise RuntimeError(
            f"拆分序号 {operation.position:03d} 超出当前 "
            f"{len(chapters)} 个正文项目。"
        )
    if len(operation.titles) < 2:
        raise RuntimeError("一次拆分至少需要两个新章节标题。")
    index = operation.position - 1
    source_title, source_body = chapters[index]
    source_parent = (
        explicit_hierarchy_path(source_title) or toc_path(source_title)
    )[:-1]
    for title in operation.titles:
        path = explicit_hierarchy_path(title) or toc_path(title)
        if path[:-1] != source_parent:
            raise RuntimeError("拆分后的章节标题必须保留原分部或目录分支。")
    # Re-run the page splitter with the first requested title temporarily
    # restored at the source start. This recovers explicit body conventions
    # such as `24.标题` / `27．标题` even from an older cached range item.
    detected = split_chapters(
        source_title,
        f"{operation.titles[0]}\n{source_body}",
    )
    desired_spans = [
        chapter_span((explicit_hierarchy_path(title) or toc_path(title))[-1])
        for title in operation.titles
    ]
    detected_spans = [
        chapter_span((explicit_hierarchy_path(title) or toc_path(title))[-1])
        for title, _ in detected
    ]
    if (
        len(detected) == len(operation.titles)
        and all(span and span[0] == span[1] for span in desired_spans)
        and detected_spans == desired_spans
        and all(visible_body_character_count(body) >= 30 for _, body in detected)
    ):
        recovered = [
            (normalize_manual_title(title), body)
            for title, (_, body) in zip(operation.titles, detected)
        ]
        revised = [
            *chapters[:index],
            *recovered,
            *chapters[index + 1:],
        ]
        return revised, [
            f"✓ 【拆分记录】第{operation.position:03d}项【{source_title}】 → "
            + " / ".join(f"【{title}】" for title in operation.titles)
            + "；已按正文内的数字标题精确定位。"
        ]

    requests = [
        ManualChapterRequest(title, 0, subindex)
        for subindex, title in enumerate(operation.titles, 1)
    ]
    located_chapters, location_reports = locate_chapters_from_titles(
        [(source_title, source_body)],
        requests,
    )
    if any(report.startswith("⛔") for report in location_reports):
        raise RuntimeError("拆分后的正文覆盖检查未通过。")
    revised = [
        *chapters[:index],
        *located_chapters,
        *chapters[index + 1:],
    ]
    reports = [
        f"✓ 【拆分记录】第{operation.position:03d}项【{source_title}】 → "
        + " / ".join(f"【{title}】" for title in operation.titles)
        + "；已根据正文标题或可复核结构边界定位。"
    ]
    for report in location_reports:
        if "结构边界推定" in report:
            reports.append("⚠ 【拆分定位】使用了段内空行结构边界，请重点核对两侧正文。")
            break
    return revised, reports


def apply_merge_operations(
    chapters: list[tuple[str, str]],
    operations: Iterable[object],
) -> tuple[list[tuple[str, str]], list[str]]:
    revised = list(chapters)
    reports: list[str] = []
    for operation in operations:
        if isinstance(operation, MergeOperation):
            revised, operation_reports = apply_merge_operation(revised, operation)
        elif isinstance(operation, SplitOperation):
            revised, operation_reports = apply_split_operation(revised, operation)
        else:
            raise RuntimeError("遇到无法识别的交互分章操作。")
        reports.extend(operation_reports)
    return revised, reports


def author_note_preview_lines(chapters: list[tuple[str, str]]) -> list[str]:
    notes: list[str] = []
    for chapter_index, (title, body) in enumerate(chapters, 1):
        for line in body.splitlines():
            if line.startswith(AUTHOR_NOTE_HEAD_PREFIX):
                label = "章首"
                text = line[len(AUTHOR_NOTE_HEAD_PREFIX):].strip()
            elif line.startswith(AUTHOR_NOTE_TAIL_PREFIX):
                label = "章尾"
                text = line[len(AUTHOR_NOTE_TAIL_PREFIX):].strip()
            else:
                continue
            preview = text[:200] + ("…" if len(text) > 200 else "")
            notes.append(
                f"{chapter_index:03d} [{label}] {title}：{preview}"
            )
    return notes


def sequential_chapter_subparts(duplicates: list[tuple[int, str]]) -> bool:
    """Return True when consecutive same-number items are ordered subparts such as (一)..(六)."""
    if len(duplicates) < 2:
        return False
    indices = [index for index, _ in duplicates]
    if indices != list(range(indices[0], indices[0] + len(indices))):
        return False
    numeric_parts: list[tuple[str, int]] = []
    phase_parts: list[tuple[str, int]] = []
    for _, title in duplicates:
        numeric_match = re.search(
            r"[（(]\s*(?P<num>[0-9０-９一二三四五六七八九十百千两〇零]+)\s*[）)]",
            title,
        )
        if numeric_match:
            base = re.sub(r"\s+", "", title[:numeric_match.start()])
            number = number_token_value(normalize_digits(numeric_match.group("num")))
            numeric_parts.append((base, number))
            continue
        phase_match = re.search(r"[（(]\s*(?P<phase>上|中|下)\s*[）)]", title)
        if phase_match:
            base = re.sub(r"\s+", "", title[:phase_match.start()])
            phase = {"上": 1, "中": 2, "下": 3}[phase_match.group("phase")]
            phase_parts.append((base, phase))
            continue
        return False
    if len(numeric_parts) == len(duplicates):
        bases = {base for base, _ in numeric_parts}
        numbers = [num for _, num in numeric_parts]
        return len(bases) == 1 and numbers == list(range(1, len(numbers) + 1))
    if len(phase_parts) == len(duplicates):
        bases = {base for base, _ in phase_parts}
        phases = [phase for _, phase in phase_parts]
        return len(bases) == 1 and (phases == [1, 3] or phases == list(range(1, len(phases) + 1)))
    return False


def chapter_gap_reports(chapters: list[tuple[str, str]]) -> list[str]:
    """Report gaps, duplicate numbers and reversed order without silent repairs."""
    groups: dict[tuple[tuple[str, ...], str], list[tuple[int, int, str]]] = {}
    for index, (title, _) in enumerate(chapters, 1):
        path = explicit_hierarchy_path(title) or toc_path(title)
        if not path:
            continue
        matches = [
            match
            for match in TOC_ORDINAL_RE.finditer(path[-1])
            if match.group("unit") in {"章", "话", "回", "集"}
        ]
        if not matches:
            continue
        match = matches[-1]
        number_text = normalize_digits(match.group("number"))
        if re.search(r"[-－—~～至到]", number_text):
            continue
        groups.setdefault((tuple(path[:-1]), match.group("unit")), []).append(
            (index, number_token_value(number_text), title)
        )
    reports: list[str] = []
    for (parent, unit), items in groups.items():
        label = " → ".join(parent) if parent else "正文"
        by_number: dict[int, list[tuple[int, str]]] = {}
        for index, number, title in items:
            by_number.setdefault(number, []).append((index, title))
        for number, duplicates in by_number.items():
            if len(duplicates) < 2 or sequential_chapter_subparts(duplicates):
                continue
            positions = "、".join(f"第{index:03d}项" for index, _ in duplicates)
            reports.append(
                f"⚠ {label}存在重复编号“第{number}{unit}”：{positions}。"
                "请结合相邻章号和正文标题核对，脚本不会静默改写作者编号。"
            )
            if (
                len(duplicates) == 2
                and number + 1 not in by_number
                and any(value > number + 1 for value in by_number)
            ):
                reports.append(
                    f"  建议重点核对第{duplicates[1][0]:03d}项是否应为第{number + 1}{unit}；"
                    "只需修改该行标题，左侧稳定来源编号及后续各行编号都不用改。"
                )
        ordered_numbers = [number for _, number, _ in items]
        for left, right in zip(items, items[1:]):
            if right[1] < left[1]:
                reports.append(
                    f"⚠ {label}疑似倒序：第{left[0]:03d}项为第{left[1]}{unit}，"
                    f"其后第{right[0]:03d}项为第{right[1]}{unit}；可移动方案中的整行调整。"
                )
        numbers = set(ordered_numbers)
        if len(numbers) >= 3:
            missing = sorted(set(range(min(numbers), max(numbers) + 1)) - numbers)
            if missing:
                missing_text = "、".join(f"第{number}{unit}" for number in missing)
                reports.append(
                    f"⚠ {label}存在编号缺口：{missing_text}；"
                    "请检查是否有合章、错号或漏抓正文，脚本没有生成空章。"
                )
    return reports


def range_split_suggestion_reports(
    source_chapters: list[tuple[str, str]],
    exclude_source_indices: set[int] | None = None,
) -> list[str]:
    """Offer copyable .1/.2 split lines when a source item declares a range."""
    excluded = exclude_source_indices or set()
    reports: list[str] = []
    for source_index, (title, body) in enumerate(source_chapters, 1):
        if source_index - 1 in excluded:
            continue
        span = chapter_span(title)
        if not span or span[0] == span[1]:
            continue
        found: dict[int, str] = {}
        for line in body.splitlines():
            visible = line[len(SUBHEADING_PREFIX):] if line.startswith(SUBHEADING_PREFIX) else line
            visible = visible.strip()
            if not visible or len(visible) > 180 or not likely_body_heading(visible):
                continue
            body_span = chapter_span(visible)
            if (
                body_span
                and body_span[0] == body_span[1]
                and span[0] <= body_span[0] <= span[1]
            ):
                found.setdefault(body_span[0], normalize_manual_title(visible))
        if len(found) >= 2:
            suggestions = "\n".join(
                f"    {source_index:03d}.{subindex} | {chapter_title}"
                for subindex, (_, chapter_title) in enumerate(sorted(found.items()), 1)
            )
            reports.append(
                f"⚠ 原第{source_index:03d}段“{normalize_manual_title(title)}”疑似包含多章；"
                "如需拆开，可把原整数行替换为：\n" + suggestions
            )
        else:
            body_lines = body.splitlines()
            blank_boundaries = sum(
                1
                for left, right in zip(body_lines, body_lines[1:])
                if not left.strip() and right.strip()
            )
            path = explicit_hierarchy_path(title) or toc_path(title)
            parent = " · ".join(path[:-1])
            ordinal_matches = [
                match
                for match in TOC_ORDINAL_RE.finditer(path[-1])
                if match.group("unit") in {"章", "回", "话", "节", "集"}
            ]
            unit = ordinal_matches[-1].group("unit") if ordinal_matches else "章"
            if unit == "集":
                unit = "章"
            template_lines = []
            for subindex, number in enumerate(range(span[0], span[1] + 1), 1):
                leaf = f"第{number}{unit} 【请填写正确章名】"
                suggested_title = f"{parent} · {leaf}" if parent else leaf
                template_lines.append(
                    f"    {source_index:03d}.{subindex} | {suggested_title}"
                )
            templates = "\n".join(template_lines)
            if blank_boundaries:
                reports.append(
                    f"⚠ 原第{source_index:03d}段使用范围标题“{normalize_manual_title(title)}”。"
                    f"正文内检测到 {blank_boundaries} 个明显段间空行，可作为次级定位依据；"
                    "若确认含多章，请删除原整数行并采用以下模板，"
                    "把【请填写正确章名】替换为真实章名：\n"
                    f"{templates}"
                )
            else:
                reports.append(
                    f"⚠ 原第{source_index:03d}段使用范围标题“{normalize_manual_title(title)}”，"
                    "但正文内没有检测到可复核的标题或段间空行，暂不推荐强制拆分。"
                )
    return reports


def range_suggestion_comment_lines(
    source_chapters: list[tuple[str, str]],
    exclude_source_indices: set[int] | None = None,
) -> list[str]:
    reports = range_split_suggestion_reports(
        source_chapters,
        exclude_source_indices,
    )
    if not reports:
        return []
    lines = [
        RANGE_SUGGESTION_START,
        "# 下列内容是注释，不会参与输出；按提示替换章节区中的原整数行。",
    ]
    for report in reports:
        lines.extend(f"# {line}" for line in report.splitlines())
    lines.append(RANGE_SUGGESTION_END)
    return lines


def refresh_chapter_plan_range_suggestions(
    path: Path,
    source_chapters: list[tuple[str, str]],
    exclude_source_indices: set[int] | None = None,
) -> None:
    """Refresh only the generated suggestion comments in an existing plan."""
    try:
        original_lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f"无法更新分章建议 {path}：{error}") from error
    retained: list[str] = []
    skipping = False
    for line in original_lines:
        if line.strip() == RANGE_SUGGESTION_START:
            skipping = True
            continue
        if skipping and line.strip() == RANGE_SUGGESTION_END:
            skipping = False
            continue
        if not skipping:
            retained.append(line)
    block = range_suggestion_comment_lines(
        source_chapters,
        exclude_source_indices,
    )
    if block:
        insert_at = next(
            (
                index
                for index, line in enumerate(retained)
                if line.strip() == "# ---------- 最终章节及顺序 ----------"
            ),
            len(retained),
        )
        retained[insert_at:insert_at] = [*block, ""]
    path.write_text("\n".join(retained).rstrip() + "\n", encoding="utf-8")


def write_chapter_preview(
    path: Path,
    metadata: BookMetadata,
    chapters: list[tuple[str, str]],
    reports: list[str] | None = None,
    cleanup_candidates: Iterable[CleanupCandidate] = (),
    cleanup_decisions: dict[str, str] | None = None,
) -> None:
    cleanup_items = list(cleanup_candidates)
    choices = cleanup_decisions or {}
    cleanup_lines = [
        f"{index:03d} [{choices.get(candidate.key, '删除')}] "
        f"{candidate.reason}（出现 {candidate.occurrences} 次）：{candidate.text}"
        for index, candidate in enumerate(cleanup_items, 1)
    ]
    author_notes = author_note_preview_lines(chapters)
    paths = chapter_toc_paths(chapters)
    top_sections = {path[0] for path in paths if len(path) >= 2}
    special_count = sum(1 for title, _ in chapters if is_special_chapter_title(title))
    lines = [
        f"书名：{metadata.title}",
        f"作者：{metadata.author or '未署名'}",
        f"来源：{metadata.source_url or '未提供'}",
        "简介：",
        metadata.description or "（网页未提供明确简介）",
        "",
        f"正文项目：{len(chapters)}（数字正文 {len(chapters) - special_count}，"
        f"序章/番外/彩蛋/后记等 {special_count}，一级分部 {len(top_sections)}）",
        f"作者独白：{len(author_notes)} 条；疑似无效内容：{len(cleanup_items)} 类。",
        "说明：本文件仅供预览；需要调整时，请编辑脚本另行生成的“分章方案”文件。",
        "",
        *(["校对提示：", *(reports or []), ""] if reports else []),
        *(
            [
                "疑似无效内容（修改请编辑分章方案中的‘删除/保留’）：",
                *cleanup_lines,
                "",
            ]
            if cleanup_lines
            else []
        ),
        *(
            ["作者独白归属：", *author_notes, ""]
            if author_notes
            else []
        ),
        *chapter_preview_lines(chapters),
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def unique_plan_path(destination: Path, stem: str) -> Path:
    candidate = destination / f"{stem}.分章方案.txt"
    if not candidate.exists():
        return candidate
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    return destination / f"{stem}.分章方案-{timestamp}.txt"


def related_review_path(plan_path: Path, label: str) -> Path:
    """Create a readable sibling name for review snapshots and reports."""
    stem = plan_path.stem.replace(".分章方案", "")
    return plan_path.with_name(f"{stem}.{label}.txt")


def try_open_review(path: Path) -> None:
    if sys.platform != "darwin":
        return
    try:
        subprocess.Popen(
            ["open", "-t", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print("已尝试用默认文本编辑器打开分章方案。")
    except OSError:
        pass


def review_before_export(
    destination: Path,
    metadata: BookMetadata,
    chapters: list[tuple[str, str]],
    *,
    auto_accept: bool,
    source_chapters: list[tuple[str, str]] | None = None,
    imported_plan: Path | None = None,
    imported_cache: Path | None = None,
    location_reports: list[str] | None = None,
    manual_requests: list[ManualChapterRequest] | None = None,
    cleanup_candidates: Iterable[CleanupCandidate] = (),
    cleanup_decisions: dict[str, str] | None = None,
    manual_links: Iterable[str] = (),
    merge_operations: Iterable[object] = (),
    download_timeout: int = 30,
    download_retries: int = 2,
    download_delay: float = 0.8,
) -> tuple[BookMetadata, list[tuple[str, str]]] | None:
    """Preview, locate a title-only manual plan, and require explicit approval."""
    review_dir = destination / "分章校对"
    review_dir.mkdir(parents=True, exist_ok=True)
    original_stem = safe_filename(metadata.title)
    preview_path = review_dir / f"{original_stem}.分章预览.txt"
    plan_path = imported_plan
    cache_path = imported_cache
    cached_source = source_chapters or chapters
    cleanup_items = list(cleanup_candidates)
    current_cleanup_decisions = dict(cleanup_decisions or {})
    current_manual_links = list(dict.fromkeys(manual_links))
    current_metadata = metadata
    merge_base_chapters = position_author_notes(
        apply_cleanup_decisions(
            chapters,
            cleanup_items,
            current_cleanup_decisions,
        )
    )
    current_merge_operations = list(merge_operations)
    current_chapters, current_merge_reports = apply_merge_operations(
        merge_base_chapters,
        current_merge_operations,
    )
    current_reports = location_reports or []
    resolved_split_sources = {
        request.source_hint
        for request in (manual_requests or [])
        if request.source_hint is not None and request.source_subindex is not None
    }

    def active_resolved_split_sources() -> set[int]:
        interactive_titles = {
            canonical_heading(operation.source_title)
            for operation in current_merge_operations
            if isinstance(operation, SplitOperation) and operation.source_title
        }
        return resolved_split_sources | {
            index
            for index, (title, _) in enumerate(cached_source)
            if canonical_heading(title) in interactive_titles
        }

    def ensure_plan_files() -> None:
        nonlocal plan_path, cache_path
        created = plan_path is None
        if created:
            plan_path = unique_plan_path(review_dir, original_stem)
            cache_path = plan_path.with_name(
                plan_path.stem.replace(".分章方案", ".正文缓存") + ".json"
            )
            write_chapter_source_cache(
                cache_path,
                metadata,
                cached_source,
                cleanup_items,
            )
            write_chapter_plan(
                plan_path,
                current_metadata,
                cache_path,
                [title for title, _ in merge_base_chapters],
                cleanup_items,
                current_cleanup_decisions,
                source_chapters=cached_source,
                review_reports=current_reports,
                manual_links=current_manual_links,
                merge_operations=current_merge_operations,
            )
        assert plan_path is not None
        if ensure_manual_link_section(plan_path, current_manual_links):
            print(f"已为旧分章方案补上“补抓链接”校对区：{plan_path}")
        update_merge_operation_section(plan_path, current_merge_operations)
        refresh_chapter_plan_range_suggestions(
            plan_path,
            cached_source,
            active_resolved_split_sources(),
        )
        if created:
            original_path = related_review_path(plan_path, "原始识别方案")
            shutil.copy2(plan_path, original_path)
            print(f"已保存原始识别方案：{original_path}")

    def save_review_records(reports: list[str]) -> None:
        ensure_plan_files()
        assert plan_path is not None
        final_plan_path = related_review_path(plan_path, "最终确认方案")
        location_path = related_review_path(plan_path, "定位报告")
        shutil.copy2(plan_path, final_plan_path)
        write_chapter_preview(
            location_path,
            current_metadata,
            current_chapters,
            reports,
            cleanup_items,
            current_cleanup_decisions,
        )
        print(f"已保存最终确认方案：{final_plan_path}")
        print(f"已保存正文定位报告：{location_path}")

    def adopt_refreshed_source(
        refreshed_source: list[tuple[str, str]],
        refreshed_cleanup: list[CleanupCandidate],
        refresh_reports: list[str],
        requested_links: list[str],
    ) -> None:
        nonlocal cached_source, cleanup_items, current_manual_links
        nonlocal current_reports, current_chapters, resolved_split_sources
        nonlocal merge_base_chapters, current_merge_reports
        cached_source = refreshed_source
        cleanup_items = refreshed_cleanup
        current_manual_links = requested_links
        preserved_reports = [
            report
            for report in current_reports
            if not re.match(r"^\d{3}\s+〔", report)
            and not report.startswith(("✓ 正文覆盖检查", "⛔ 正文覆盖检查"))
        ]
        current_reports = list(
            dict.fromkeys([*preserved_reports, *refresh_reports])
        )
        current_merge_operations.clear()
        merge_base_chapters = position_author_notes(
            apply_cleanup_decisions(
                cached_source,
                cleanup_items,
                current_cleanup_decisions,
            )
        )
        current_chapters = list(merge_base_chapters)
        current_merge_reports = []
        resolved_split_sources = set()
        assert plan_path is not None and cache_path is not None
        write_chapter_plan(
            plan_path,
            current_metadata,
            cache_path,
            [title for title, _ in cached_source],
            cleanup_items,
            current_cleanup_decisions,
            source_chapters=cached_source,
            review_reports=current_reports,
            manual_links=current_manual_links,
            merge_operations=current_merge_operations,
        )
        manual_path = related_review_path(plan_path, "人工修改方案")
        shutil.copy2(plan_path, manual_path)
        print(f"已根据补抓链接重建正文缓存和分章方案：{plan_path}")
        print("请在新章节树中继续核对；如需调整，再次选择 E。")
        print(f"已保存本次人工修改方案：{manual_path}")

    while True:
        range_reports = range_split_suggestion_reports(
            cached_source,
            active_resolved_split_sources(),
        )
        combined_reports = list(
            dict.fromkeys(
                [
                    *current_reports,
                    *current_merge_reports,
                    *range_reports,
                    *chapter_gap_reports(current_chapters),
                ]
            )
        )
        coverage_blockers = [
            report for report in combined_reports if report.startswith("⛔")
        ]
        write_chapter_preview(
            preview_path,
            current_metadata,
            current_chapters,
            combined_reports,
            cleanup_items,
            current_cleanup_decisions,
        )
        print("\n" + "=" * 18 + " 分章预览 " + "=" * 18)
        print(f"书名：{current_metadata.title}")
        print(f"作者：{current_metadata.author or '未署名'}")
        print(f"来源：{current_metadata.source_url or '未提供'}")
        if current_metadata.description:
            print("简介：")
            print(current_metadata.description)
        else:
            print("简介：（网页未提供明确简介）")
        print("-" * 48)
        if combined_reports:
            print("校对提示：")
            print("\n".join(combined_reports))
            print("-" * 48)
        if cleanup_items:
            print(f"疑似无效内容：{len(cleanup_items)} 类（默认删除，可在分章方案中改为保留）")
            for index, candidate in enumerate(cleanup_items, 1):
                action = current_cleanup_decisions.get(candidate.key, "删除")
                preview = candidate.text[:160] + ("…" if len(candidate.text) > 160 else "")
                print(
                    f"{index:03d} [{action}] {candidate.reason}"
                    f"（出现 {candidate.occurrences} 次）：{preview}"
                )
            print("-" * 48)
        author_notes = author_note_preview_lines(current_chapters)
        if author_notes:
            print(f"作者独白：{len(author_notes)} 条（已按网页位置归到最近章节的章首或章尾）")
            print("\n".join(author_notes))
            print("-" * 48)
        print("\n".join(chapter_preview_lines(current_chapters)))
        print("=" * 48)
        print(f"共 {len(current_chapters)} 个正文项目。完整预览：{preview_path}")
        print("此时尚未生成或覆盖最终 TXT / EPUB。")

        if auto_accept:
            if coverage_blockers:
                raise RuntimeError(
                    "使用 --yes 时正文覆盖检查必须全部通过；请在交互模式打开分章方案核对。"
                )
            print("已使用 --yes 自动确认上述分章。")
            save_review_records(combined_reports)
            return current_metadata, current_chapters
        if not sys.stdin.isatty():
            raise RuntimeError(
                "当前不是交互式终端，无法等待分章确认。请在终端运行，"
                "或确认自动结果后加 --yes。"
            )

        choice = input(
            "确认书籍信息和分章？输入 Y 生成，E 编辑方案，"
            "L 补抓正确链接，P 合并章节，S 拆分章节，"
            "U 撤销操作，Q 暂不生成："
        ).strip().lower()
        if choice in {"y", "yes"}:
            if coverage_blockers:
                override = input(
                    "仍有原正文段未纳入。若确认这些整段应舍弃，请输入 KEEP；"
                    "否则直接回车返回修改："
                ).strip()
                if override != "KEEP":
                    print("未放行遗漏正文，请选择 E 修改分章方案。")
                    continue
            save_review_records(combined_reports)
            return current_metadata, current_chapters
        if choice in {"q", "quit"}:
            if plan_path:
                print(f"已保留分章方案：{plan_path}")
            if cache_path:
                print(f"已保留正文缓存：{cache_path}")
            print("已取消；本次没有生成或覆盖最终 TXT / EPUB。")
            return None
        if choice in {"p", "merge"}:
            print(
                "输入要合并的当前预览序号；支持 035-036、035 036，"
                "也可逐行输入。直接回车结束选择。"
            )
            entered_positions: list[str] = []
            while True:
                value = input("合并章节序号：").strip()
                if not value:
                    break
                entered_positions.append(value)
            if not entered_positions:
                print("未输入章节序号，已取消合并。")
                continue
            try:
                positions = parse_merge_positions(entered_positions)
                if positions[-1] > len(current_chapters):
                    raise RuntimeError(
                        f"当前只有 {len(current_chapters)} 个正文项目。"
                    )
                suggested_title = suggested_merged_chapter_title(
                    current_chapters,
                    positions,
                )
                # Validate continuity and parent branch before asking for a title.
                apply_merge_operation(
                    current_chapters,
                    MergeOperation(positions, suggested_title, False),
                )
            except RuntimeError as error:
                print(f"无法合并：{error}")
                continue
            print("准备合并：")
            for position in positions:
                title, body = current_chapters[position - 1]
                body_size = visible_body_character_count(body)
                print(f"  {position:03d} | {title} （正文 {body_size} 字）")
            suggested_path = (
                explicit_hierarchy_path(suggested_title)
                or toc_path(suggested_title)
            )
            suggested_leaf = suggested_path[-1]
            entered_title = input(
                f"合并标题（直接回车采用“{suggested_leaf}”）："
            ).strip()
            try:
                merged_title = (
                    qualify_merged_chapter_title(entered_title, suggested_title)
                    if entered_title
                    else suggested_title
                )
            except RuntimeError as error:
                print(f"合并标题无效：{error}")
                continue
            renumber_choice = input(
                "合并后是否在当前分部内连续重排后续章号？"
                "直接回车/Y 重排，N 保留原章号，C 取消："
            ).strip().lower()
            if renumber_choice in {"c", "cancel"}:
                print("已取消合并。")
                continue
            if renumber_choice not in {"", "y", "yes", "n", "no"}:
                print("未识别该选择，已取消合并。")
                continue
            operation = MergeOperation(
                positions,
                merged_title,
                renumber_choice not in {"n", "no"},
            )
            proposed_operations = [*current_merge_operations, operation]
            try:
                proposed_chapters, proposed_reports = apply_merge_operations(
                    merge_base_chapters,
                    proposed_operations,
                )
            except RuntimeError as error:
                print(f"合并失败：{error}")
                continue
            current_merge_operations = proposed_operations
            current_chapters = proposed_chapters
            current_merge_reports = proposed_reports
            ensure_plan_files()
            assert plan_path is not None
            update_merge_operation_section(plan_path, current_merge_operations)
            print("合并已记录，下面重新生成序号并显示完整章节树。")
            continue
        if choice in {"s", "split"}:
            entered_position = input("请输入要拆分的当前预览序号：").strip()
            if not entered_position:
                print("未输入章节序号，已取消拆分。")
                continue
            if not entered_position.isdigit():
                print("拆分序号必须是当前预览中的整数。")
                continue
            position = int(entered_position)
            if not 1 <= position <= len(current_chapters):
                print(f"当前只有 {len(current_chapters)} 个正文项目。")
                continue
            source_title, source_body = current_chapters[position - 1]
            try:
                suggested_titles = suggested_split_chapter_titles(
                    source_title,
                    source_body,
                )
            except RuntimeError as error:
                print(f"无法自动提出安全的拆分方案：{error}")
                print("可选择 E，使用同段 .1/.2 方式输入已核实的正确章名。")
                continue
            print(f"准备拆分 {position:03d} | {source_title}：")
            revised_titles: list[str] = []
            title_error = False
            for subindex, suggested_title in enumerate(suggested_titles, 1):
                path = explicit_hierarchy_path(suggested_title) or toc_path(suggested_title)
                leaf = path[-1]
                entered_title = input(
                    f"第{subindex}个标题（直接回车采用“{leaf}”）："
                ).strip()
                try:
                    revised_titles.append(
                        qualify_merged_chapter_title(entered_title, suggested_title)
                        if entered_title
                        else suggested_title
                    )
                except RuntimeError as error:
                    print(f"拆分标题无效：{error}")
                    title_error = True
                    break
            if title_error:
                continue
            operation = SplitOperation(
                position,
                tuple(revised_titles),
                source_title,
            )
            try:
                trial_chapters, trial_reports = apply_split_operation(
                    current_chapters,
                    operation,
                )
            except RuntimeError as error:
                print(f"无法定位拆分边界：{error}")
                continue
            print("拆分定位结果：")
            for offset in range(len(revised_titles)):
                title, body = trial_chapters[position - 1 + offset]
                print(
                    f"  {position + offset:03d} | {title} "
                    f"（正文 {visible_body_character_count(body)} 字）"
                )
            for report in trial_reports:
                print(report)
            confirmation = input("确认保留这次拆分？Y 确认，其他键取消：").strip().lower()
            if confirmation not in {"y", "yes"}:
                print("已取消拆分。")
                continue
            proposed_operations = [*current_merge_operations, operation]
            try:
                proposed_chapters, proposed_reports = apply_merge_operations(
                    merge_base_chapters,
                    proposed_operations,
                )
            except RuntimeError as error:
                print(f"拆分失败：{error}")
                continue
            current_merge_operations = proposed_operations
            current_chapters = proposed_chapters
            current_merge_reports = proposed_reports
            ensure_plan_files()
            assert plan_path is not None
            update_merge_operation_section(plan_path, current_merge_operations)
            print("拆分已记录，下面重新生成序号并显示完整章节树。")
            continue
        if choice in {"u", "undo"}:
            if not current_merge_operations:
                print("当前没有可撤销的交互合并。")
                continue
            removed_operation = current_merge_operations.pop()
            current_chapters, current_merge_reports = apply_merge_operations(
                merge_base_chapters,
                current_merge_operations,
            )
            ensure_plan_files()
            assert plan_path is not None
            update_merge_operation_section(plan_path, current_merge_operations)
            print(
                "已撤销最近一次"
                + (
                    "合并："
                    + ",".join(f"{value:03d}" for value in removed_operation.positions)
                    if isinstance(removed_operation, MergeOperation)
                    else f"拆分：{removed_operation.position:03d}"
                )
            )
            continue
        if choice in {"l", "link"}:
            ensure_plan_files()
            if current_manual_links:
                print("当前已补抓链接：")
                print("\n".join(f"  {url}" for url in current_manual_links))
            print("粘贴人工核实的正确网址；可连续输入多个，直接回车结束。")
            requested_links = list(current_manual_links)
            while True:
                raw_url = input("正确章节网址：").strip()
                if not raw_url:
                    break
                try:
                    requested_links.append(normalize_manual_link(raw_url))
                except RuntimeError as error:
                    print(f"网址无效：{error}")
            requested_links = list(dict.fromkeys(requested_links))
            if requested_links == current_manual_links:
                print("没有新增补抓链接，继续显示当前预览。")
                continue
            assert cache_path is not None
            try:
                (
                    refreshed_source,
                    refreshed_cleanup,
                    links_refreshed,
                    refresh_reports,
                ) = refresh_cache_from_manual_links(
                    cache_path,
                    current_metadata,
                    requested_links,
                    download_timeout,
                    download_retries,
                    download_delay,
                )
            except RuntimeError as error:
                print(f"补抓链接处理失败：{error}")
                continue
            if links_refreshed:
                adopt_refreshed_source(
                    refreshed_source,
                    refreshed_cleanup,
                    refresh_reports,
                    requested_links,
                )
            continue
        if choice not in {"e", "edit"}:
            print("请输入 Y、E、L、P、S、U 或 Q。")
            continue

        ensure_plan_files()
        print(f"分章方案：{plan_path}")
        if range_reports:
            print("已把本书的范围拆章建议和可复制模板写入分章方案。")
        print("可修改书名、作者、来源网址和简介；移动带编号的章节整行即可调整顺序。")
        print("同一原正文段拆成多章时使用 065.1、065.2；它们都只在原第065段内定位。")
        print("小数编号不是最终章序，后续066等稳定编号不需要跟着修改。")
        print("其他新增漏分章节只写原文中可识别的正确标题，不要添加定位编号。")
        print("目录给错网页时，在“补抓链接”行粘贴正确网址；R 后会重建缓存和章节树。")
        print("疑似无效内容若被误删，把对应清理项中的“删除”改成“保留”。")
        print("保存后，脚本会根据稳定编号或标题自动定位正文。")
        try_open_review(plan_path)

        while True:
            edit_choice = input("保存后输入 R 重新读取，E 再次打开，Q 暂不生成：").strip().lower()
            if edit_choice in {"q", "quit"}:
                print(f"已保留分章方案：{plan_path}")
                print("以后可用 --import-plan 导入，不必重新下载。")
                return None
            if edit_choice in {"e", "edit"}:
                try_open_review(plan_path)
                continue
            if edit_choice not in {"r", "read", "reload"}:
                print("请输入 R、E 或 Q。")
                continue
            try:
                (
                    current_metadata,
                    cache_name,
                    desired_titles,
                    current_cleanup_decisions,
                    requested_manual_links,
                ) = read_chapter_plan(plan_path)
                current_merge_operations = read_merge_operations(plan_path)
                cache_path = plan_path.parent / cache_name
                (
                    cached_source,
                    cleanup_items,
                    links_refreshed,
                    link_refresh_reports,
                ) = refresh_cache_from_manual_links(
                    cache_path,
                    current_metadata,
                    requested_manual_links,
                    download_timeout,
                    download_retries,
                    download_delay,
                )
                current_manual_links = requested_manual_links
                if links_refreshed:
                    adopt_refreshed_source(
                        cached_source,
                        cleanup_items,
                        link_refresh_reports,
                        requested_manual_links,
                    )
                    break
                located_chapters, current_reports = locate_chapters_from_titles(
                    cached_source,
                    desired_titles,
                )
                resolved_split_sources = {
                    request.source_hint
                    for request in desired_titles
                    if request.source_hint is not None
                    and request.source_subindex is not None
                }
                merge_base_chapters = position_author_notes(
                    apply_cleanup_decisions(
                        located_chapters,
                        cleanup_items,
                        current_cleanup_decisions,
                    )
                )
                current_chapters, current_merge_reports = apply_merge_operations(
                    merge_base_chapters,
                    current_merge_operations,
                )
                assert plan_path is not None
                refresh_chapter_plan_range_suggestions(
                    plan_path,
                    cached_source,
                    active_resolved_split_sources(),
                )
                manual_path = related_review_path(plan_path, "人工修改方案")
                shutil.copy2(plan_path, manual_path)
                print(f"已保存本次人工修改方案：{manual_path}")
            except RuntimeError as error:
                print(f"分章方案或正文定位有误：{error}")
                continue
            print("已按标题重新定位正文，下面显示定位结果和新的分章预览。")
            break


def write_final_outputs(
    destination: Path,
    metadata: BookMetadata,
    chapters: list[tuple[str, str]],
) -> tuple[Path, Path]:
    """Write both formats to temporary files, then publish them together."""
    chapters = [
        (normalize_chapter_title_spacing(title), body)
        for title, body in chapters
    ]
    for index, (title, body) in enumerate(chapters, 1):
        if not title.strip() or len(re.sub(r"\s+", "", body)) < 2:
            raise RuntimeError(f"输出前检查失败：第 {index:03d} 项标题或正文为空。")
        if AUTHOR_NOTE_RAW_PREFIX in body or CLEANUP_MARKER_PREFIX in body:
            raise RuntimeError(
                f"输出前检查失败：第 {index:03d} 项仍含未处理的内部校对标记。"
            )
    destination.mkdir(parents=True, exist_ok=True)
    stem = safe_filename(metadata.title)
    txt_path = destination / f"{stem}.txt"
    epub_path = destination / f"{stem}.epub"
    token = uuid.uuid4().hex
    temporary_txt = destination / f".{stem}.{token}.txt.tmp"
    temporary_epub = destination / f".{stem}.{token}.epub.tmp"
    try:
        write_txt(temporary_txt, metadata, chapters)
        write_epub(temporary_epub, metadata, chapters)
        temporary_txt.replace(txt_path)
        temporary_epub.replace(epub_path)
    finally:
        for temporary in (temporary_txt, temporary_epub):
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
    return txt_path, epub_path


def _make_cool18_search_parser(page_url: str):
    if is_cool18_threadsearch_url(page_url):
        return Cool18ThreadSearchParser(page_url)
    return Cool18SearchParser(page_url)


def _cool18_url_page_number(url: str) -> int | None:
    token = dict(parse_qsl(urlsplit(url).query, keep_blank_values=True)).get("p", "").strip()
    if token.isdigit() and int(token) >= 1:
        return int(token)
    return None


def cool18_search_page_info(html_text: str, page_url: str = "https://www.cool18.com/search.php") -> tuple[int, int]:
    """Return (current_page, total_pages) parsed from a Cool18 search page."""
    parser = _make_cool18_search_parser(page_url)
    parser.feed(html_text)
    current = parser.current_page or _cool18_url_page_number(page_url) or 1
    total = parser.total_pages or current
    return current, max(current, total)


def cool18_search_catalog_note(
    html_text: str,
    url: str,
    shown_count: int,
    links: list[Link] | None = None,
) -> str:
    """Return a short user-facing summary when Cool18 search results span multiple pages."""
    if not is_cool18_search_url(url):
        return ""
    summary = next((link.page_summary for link in (links or []) if link.page_summary is not None), None)
    if summary is not None:
        start_page, end_page, total_pages, hit_limit = summary
    else:
        start_page, total_pages = cool18_search_page_info(html_text, url)
        end_page = min(total_pages, start_page + COOL18_SEARCH_MAX_PAGES - 1)
        hit_limit = total_pages > end_page
    if total_pages is not None and total_pages > end_page:
        return (
            f"搜索共 {total_pages} 页，当前已抓取第 {start_page}-{end_page} 页共 {shown_count} 条去重结果；"
            "如需更多结果请细化搜索关键词。"
        )
    if hit_limit:
        return (
            f"当前已抓取第 {start_page}-{end_page} 页共 {shown_count} 条去重结果（已达单次 {COOL18_SEARCH_MAX_PAGES} 页上限）；"
            "如需更多结果请细化搜索关键词。"
        )
    if end_page > start_page:
        total_label = f"（共 {total_pages} 页）" if total_pages is not None else ""
        return f"已合并第 {start_page}-{end_page} 页{total_label}共 {shown_count} 条去重搜索结果。"
    return ""


_COOL18_GENERIC_TAGS = frozenset({"原创", "转载", "完结", "连载", "求书", "讨论", "公告", "合集"})


def _cool18_wrapped_work_title(subject: str) -> str:
    for pattern in (r"【(?P<title>[^】]{2,160})】", r"《(?P<title>[^》]{2,160})》"):
        for match in re.finditer(pattern, subject):
            candidate = re.sub(r"\s+", " ", match.group("title")).strip()
            if candidate not in _COOL18_GENERIC_TAGS:
                return candidate
    return ""


def _cool18_work_identity(subject: str) -> tuple[str, str, bool]:
    """Return (raw_work_title, normalized_key, is_truncated) for grouping search entries."""
    raw = _cool18_wrapped_work_title(subject)
    if raw:
        truncated = raw.endswith(("…", "...", ".."))
        cleaned = re.sub(r"(?:…|\.{2,})\s*$", "", raw).strip()
        key = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", cleaned).lower())
        return raw, key, truncated
    plain = re.sub(r"\s*(?:作\s*者|原\s*作)\s*[：:].*$", "", subject).strip()
    key = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", plain).lower())
    return plain, key, False


def _cool18_search_series_sort_key(path: tuple[str, ...]) -> tuple[int, int, int, tuple[str, ...]]:
    if not path:
        return (0, 0, 0, path)
    normalized = normalize_ordinal_numbers(path[-1])
    ordinal = re.match(r"^第(?P<number>[0-9]+)(?P<unit>部|卷|篇)(?:\s|$)", normalized)
    if ordinal:
        unit_order = {"部": 0, "卷": 1, "篇": 2}[ordinal.group("unit")]
        return (1, unit_order, int(ordinal.group("number")), path)
    branch_order = 1 if path[-1].endswith("线") else 0
    return (2, branch_order, 0, path)


def _cool18_search_entry_sort_key(
    entry: Cool18SearchEntry,
) -> tuple[tuple[int, int, int, tuple[str, ...]], int, tuple[int, ...], int, int, tuple[int, ...], str, int]:
    subject = entry.subject
    installment = parse_installment_link(subject)
    if installment:
        stage = 0 if special_chapter_stage(subject) == 0 else (2 if is_special_installment(subject) else 1)
        start = installment.sort_start or (10**9,)
        finish = installment.sort_end or start
        return (
            _cool18_search_series_sort_key(installment.series_path),
            stage,
            start,
            installment.phase_order,
            installment.subpart,
            finish,
            entry.posted_at or "9999",
            -entry.order,
        )
    after_work = re.sub(r"^\s*(?:【[^】]{1,160}】|《[^》]{1,160}》)\s*", "", subject).strip()
    after_work = re.sub(r"\s*(?:作\s*者|原\s*作)\s*[：:].*$", "", after_work).strip()
    raw_stage = special_chapter_stage(after_work)
    number = chapter_number(after_work)
    if number is None:
        bare = re.match(r"^(?:第\s*)?([0-9]+)\b", after_work)
        if bare:
            number = int(bare.group(1))
    if number is not None:
        stage = 0 if raw_stage == 0 else (2 if raw_stage in {3, 4} else 1)
        num_tuple = (number,)
        return ((0, 0, 0, ()), stage, num_tuple, -2, -1, num_tuple, entry.posted_at or "9999", -entry.order)
    stage = 0 if raw_stage == 0 else (2 if raw_stage in {3, 4} else 3)
    return ((0, 0, 0, ()), stage, (10**9,), -2, -1, (10**9,), entry.posted_at or "9999", -entry.order)


def sort_cool18_search_entries(entries: list[Cool18SearchEntry]) -> list[Cool18SearchEntry]:
    """Group search entries by work and sort each work's installments ascending."""
    if not entries:
        return []
    raw_keys = [_cool18_work_identity(entry.subject) for entry in entries]
    canonical_keys: dict[str, str] = {}
    all_keys = sorted({key for _, key, _ in raw_keys if key}, key=len, reverse=True)
    for _, key, truncated in raw_keys:
        if not key or key in canonical_keys:
            continue
        target = key
        if truncated and len(key) >= 4:
            for candidate in all_keys:
                if len(candidate) > len(key) and candidate.startswith(key):
                    target = candidate
                    break
        canonical_keys[key] = target

    groups: dict[str, list[Cool18SearchEntry]] = {}
    for entry, (_, key, _) in zip(entries, raw_keys):
        group_key = canonical_keys.get(key, key) or f"__item_{entry.order}"
        groups.setdefault(group_key, []).append(entry)

    ordered: list[Cool18SearchEntry] = []
    for _, group_entries in sorted(groups.items(), key=lambda item: min(e.order for e in item[1])):
        ordered.extend(sorted(group_entries, key=_cool18_search_entry_sort_key))
    return ordered


def infer_cool18_search_metadata(
    entries: list[Cool18SearchEntry],
    source_url: str,
    title_override: str | None = None,
) -> BookMetadata:
    """Infer a sensible book title and author for a Cool18 search results URL."""
    query = dict(parse_qsl(urlsplit(source_url).query, keep_blank_values=True))
    keyword = (query.get("keyword") or query.get("keywords") or "").strip()
    keyword = re.sub(r"\s+", " ", keyword).strip()

    chosen_title = ""
    if title_override and title_override.strip():
        chosen_title = re.sub(r"\s+", " ", title_override).strip()
    else:
        work_counts: Counter[str] = Counter()
        best_raw_by_key: dict[str, tuple[bool, int, str]] = {}
        for entry in entries:
            if not _cool18_wrapped_work_title(entry.subject):
                continue
            raw, key, truncated = _cool18_work_identity(entry.subject)
            if not key:
                continue
            work_counts[key] += 1
            prev = best_raw_by_key.get(key)
            score = (not truncated, len(raw), raw)
            if prev is None or (score[0], score[1]) > (prev[0], prev[1]):
                best_raw_by_key[key] = score

        # Merge truncated `…` prefix counts into the matching longer work key.
        merged_counts: Counter[str] = Counter()
        all_keys = sorted(work_counts, key=len, reverse=True)
        for key in work_counts:
            target = key
            if not best_raw_by_key[key][0] and len(key) >= 4:
                for candidate in all_keys:
                    if len(candidate) > len(key) and candidate.startswith(key):
                        target = candidate
                        break
            merged_counts[target] += work_counts[key]

        if merged_counts:
            dominant_key, dominant_count = merged_counts.most_common(1)[0]
            second_count = merged_counts.most_common(2)[1][1] if len(merged_counts) >= 2 else 0
            total_wrapped = sum(merged_counts.values())
            if len(entries) == 1 or (
                dominant_count >= 2 and (second_count < 2 or dominant_count > total_wrapped * 0.6)
            ):
                chosen_title = best_raw_by_key[dominant_key][2]

        if not chosen_title and len(entries) == 1:
            single = re.sub(
                r"\s*(?:作\s*者|原\s*作)\s*[：:].*$",
                "",
                clean_book_title(entries[0].subject),
            ).strip()
            single = re.sub(r"\s*[（(][^）)]{1,40}[）)].*$", "", single).strip()
            if len(single) >= 2:
                chosen_title = single

        if not chosen_title and len(entries) >= 2 and not merged_counts:
            stripped_titles = [
                re.sub(r"\s*[（(【\[《第].*$", "", re.sub(r"\s*(?:作\s*者|原\s*作)\s*[：:].*$", "", e.subject)).strip()
                for e in entries
            ]
            stripped_titles = [t for t in stripped_titles if len(t) >= 4]
            if len(stripped_titles) >= 2:
                first, last = min(stripped_titles), max(stripped_titles)
                prefix_chars = []
                for a, b in zip(first, last):
                    if a != b:
                        break
                    prefix_chars.append(a)
                prefix = "".join(prefix_chars).strip(" ：:·—-【】()（）《》")
                if len(prefix) >= 4:
                    chosen_title = prefix

        if not chosen_title:
            chosen_title = keyword or "Cool18 搜索结果"

    author_counts: Counter[str] = Counter()
    preferred_author_counts: Counter[str] = Counter()
    chosen_key = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", chosen_title).lower())
    for entry in entries:
        author = extract_book_author(entry.subject, "")
        if not author:
            continue
        author_counts[author] += 1
        _, entry_key, _ = _cool18_work_identity(entry.subject)
        if chosen_key and entry_key and (entry_key in chosen_key or chosen_key in entry_key):
            preferred_author_counts[author] += 1
    active_author_counts = preferred_author_counts or author_counts
    if active_author_counts:
        top_author, top_count = active_author_counts.most_common(1)[0]
        total_authored = sum(active_author_counts.values())
        chosen_author = top_author if (len(active_author_counts) == 1 or top_count >= total_authored * 0.7) else ""
    else:
        chosen_author = ""
    return BookMetadata(
        title=chosen_title,
        author=chosen_author,
        description="",
        source_url=safe_external_url(source_url) or source_url.strip(),
        status=infer_completion_status(chosen_title, "", links=entries),
    )


def format_cool18_search_entry_label(entry: Cool18SearchEntry) -> str:
    badge_parts = [part for part in (entry.board, entry.poster, entry.posted_at) if part]
    if badge_parts:
        return f"{entry.subject} [{' · '.join(badge_parts)}]"
    return entry.subject


def read_cool18_search_directory(
    url: str,
    first_html: str,
    timeout: int,
    retries: int,
    title: str | None = None,
    pattern: str | None = None,
) -> tuple[BookMetadata, list[Link]]:
    """Parse, paginate, deduplicate, and sort Cool18 search.php and threadsearch candidates."""
    parser = _make_cool18_search_parser(url)
    parser.feed(first_html)
    entries: list[Cool18SearchEntry] = []
    seen_keys: set[object] = set()

    def add_entries(page_entries: list[Cool18SearchEntry]) -> int:
        added = 0
        for entry in page_entries:
            dedup_key: object = cool18_thread_key(entry.url) or entry.url
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            entries.append(Cool18SearchEntry(
                url=entry.url,
                board=entry.board,
                subject=entry.subject,
                posted_at=entry.posted_at,
                order=len(entries),
                poster=entry.poster,
            ))
            added += 1
        return added

    add_entries(parser.entries)
    start_page = parser.current_page or _cool18_url_page_number(url) or 1
    known_total_pages = parser.total_pages
    if known_total_pages is not None:
        end_page = min(known_total_pages, start_page + COOL18_SEARCH_MAX_PAGES - 1)
    elif entries and (parser.next_url or is_cool18_threadsearch_url(url)):
        end_page = start_page + COOL18_SEARCH_MAX_PAGES - 1
    else:
        end_page = start_page
    fetched_end_page = start_page
    last_added = len(entries)
    visited_pages = {canonical_url(url)}
    current_parser = parser
    base_parts = urlsplit(url)
    base_query = [(k, v) for k, v in parse_qsl(base_parts.query, keep_blank_values=True) if k.lower() != "p"]

    for page_num in range(start_page + 1, end_page + 1):
        next_url = current_parser.page_urls.get(page_num)
        if not next_url and current_parser.next_url and page_num == (current_parser.current_page or page_num - 1) + 1:
            next_url = current_parser.next_url
        if not next_url:
            next_query = urlencode([*base_query, ("p", str(page_num))])
            next_url = urlunsplit((base_parts.scheme, base_parts.netloc, base_parts.path, next_query, ""))
        canonical_page = canonical_url(next_url)
        if canonical_page in visited_pages:
            continue
        visited_pages.add(canonical_page)
        try:
            page_html = fetch(next_url, timeout, retries)
        except ManualVerificationRequired:
            raise
        except RuntimeError:
            break
        current_parser = _make_cool18_search_parser(next_url)
        current_parser.feed(page_html)
        added = add_entries(current_parser.entries)
        if not added:
            last_added = 0
            break
        last_added = added
        fetched_end_page = page_num

    hit_page_limit = (
        (known_total_pages is not None and known_total_pages > end_page)
        or (
            known_total_pages is None
            and fetched_end_page == end_page
            and fetched_end_page > start_page
            and last_added > 0
            and bool(current_parser.next_url)
        )
    )
    page_summary = (start_page, fetched_end_page, known_total_pages, hit_page_limit)

    if pattern:
        custom = re.compile(pattern, re.I)
        entries = [
            entry for entry in entries
            if custom.search(f"{format_cool18_search_entry_label(entry)} {entry.url}")
        ]

    ordered = sort_cool18_search_entries(entries)
    metadata = infer_cool18_search_metadata(ordered, url, title)
    links = [
        Link(
            url=entry.url,
            text=format_cool18_search_entry_label(entry),
            order=index,
            kind="search",
            source_title=entry.subject,
            page_summary=page_summary,
        )
        for index, entry in enumerate(ordered)
    ]
    return metadata, links


def read_directory(url, timeout, retries, title=None, pattern=None, external=False):
    """Use identical discovery rules for previews, collection and the CLI."""
    index_html = fetch(url, timeout, retries)
    if is_cool18_search_url(url):
        metadata, links = read_cool18_search_directory(
            url,
            index_html,
            timeout,
            retries,
            title=title,
            pattern=pattern,
        )
        return index_html, metadata, links, []
    index = PageParser()
    index.feed(index_html)
    raw_readable = index.readable_text
    index_content = clean_text(
        raw_readable,
        deduplicate_adjacent_lines=not is_cool18_url(url),
    )
    metadata = extract_book_metadata(
        index.title or "未命名小说",
        index_content,
        url,
        title,
        index_html,
        raw_readable,
    )
    inline_links = discover_links(
        index_html,
        url,
        pattern,
        external,
    )
    reply_links = discover_reply_links(
        index_html,
        url,
        pattern,
        timeout,
        retries,
    )
    links: list[Link] = []
    seen_links: set[object] = set()
    for link in inline_links + reply_links:
        dedup_key: object = cool18_thread_key(link.url) or link.url
        if dedup_key not in seen_links:
            links.append(link)
            seen_links.add(dedup_key)
    if not links and not pattern and not classical_catalog(url):
        body = index.standalone_post()
        if body:
            links.append(Link(url, index.title, -1, "base", post_body=body))
    if not classical_catalog(url):
        links = sort_links(links)
    inferred_status = infer_completion_status(metadata.title, raw_readable, links=links)
    if normalize_completion_status(metadata.status) == "unknown" or inferred_status == "completed":
        metadata.status = inferred_status
    return index_html, metadata, links, reply_links


def link_id(link: Link) -> str:
    return hashlib.sha256(link.url.encode()).hexdigest()


def select_links(links: list[Link], selected: list[str]) -> list[Link]:
    # Re-discover trusted destinations even when the directory changed after preview.
    keys = set(selected)
    result = [link for link in links if link_id(link) in keys]
    if not result or len(result) != len(keys):
        raise RuntimeError("目录已变化，请重新读取目录并选择章节。")
    return result


def main(selected=None) -> int:
    cli = argparse.ArgumentParser(description="从章节目录页下载小说，生成 TXT 和 EPUB（仅标准库）。")
    cli.add_argument("url", nargs="?", help="第一章或含完整章节目录的网页 URL")
    cli.add_argument("--title", help="书名；省略时取页面标题")
    cli.add_argument("--out-dir", default=".", help="输出目录（默认当前目录）")
    cli.add_argument("--chapter-link-pattern", metavar="REGEX", help="章节链接文字或 URL 必须匹配的正则；例如 'tid=14[0-9]+'")
    cli.add_argument("--allow-external-links", action="store_true", help="允许目录链接指向不同域名")
    cli.add_argument("--delay", type=float, default=0.8, help="每次请求之间的等待秒数（默认 0.8）")
    cli.add_argument("--timeout", type=int, default=30, help="单次请求超时秒数")
    cli.add_argument("--retries", type=int, default=2, help="失败重试次数")
    cli.add_argument("--yes", action="store_true", help="非交互模式：预览后自动接受分章并输出")
    cli.add_argument("--import-plan", metavar="FILE", help="导入之前保存的分章方案和正文缓存，不重新下载")
    args = cli.parse_args()
    if args.delay < 0:
        cli.error("--delay 不能小于 0")
    destination = Path(args.out_dir).expanduser().resolve()

    if args.import_plan:
        plan_path = Path(args.import_plan).expanduser().resolve()
        (
            plan_metadata,
            cache_name,
            desired_titles,
            cleanup_decisions,
            manual_links,
        ) = read_chapter_plan(plan_path)
        merge_operations = read_merge_operations(plan_path)
        cache_path = plan_path.parent / cache_name
        (
            cached_metadata,
            source_chapters,
            cleanup_candidates,
        ) = read_chapter_source_cache(cache_path)
        metadata = BookMetadata(
            title=args.title or plan_metadata.title or cached_metadata.title,
            author=plan_metadata.author or cached_metadata.author,
            description=plan_metadata.description or cached_metadata.description,
            source_url=plan_metadata.source_url or cached_metadata.source_url,
            status=(
                plan_metadata.status
                if normalize_completion_status(plan_metadata.status) != "unknown"
                else cached_metadata.status
            ),
        )
        (
            source_chapters,
            cleanup_candidates,
            links_refreshed,
            link_refresh_reports,
        ) = refresh_cache_from_manual_links(
            cache_path,
            metadata,
            manual_links,
            args.timeout,
            args.retries,
            args.delay,
        )
        if links_refreshed:
            merge_operations = []
            desired_titles = [
                ManualChapterRequest(title, index)
                for index, (title, _) in enumerate(source_chapters)
            ]
            location_reports = link_refresh_reports
            write_chapter_plan(
                plan_path,
                metadata,
                cache_path,
                [title for title, _ in source_chapters],
                cleanup_candidates,
                cleanup_decisions,
                source_chapters=source_chapters,
                review_reports=location_reports,
                manual_links=manual_links,
            )
            chapters = source_chapters
            print("已按补抓链接重建正文缓存和分章方案。")
        else:
            chapters, location_reports = locate_chapters_from_titles(
                source_chapters,
                desired_titles,
            )
        approved = review_before_export(
            destination,
            metadata,
            chapters,
            auto_accept=args.yes,
            source_chapters=source_chapters,
            imported_plan=plan_path,
            imported_cache=cache_path,
            location_reports=location_reports,
            manual_requests=desired_titles,
            cleanup_candidates=cleanup_candidates,
            cleanup_decisions=cleanup_decisions,
            manual_links=manual_links,
            merge_operations=merge_operations,
            download_timeout=args.timeout,
            download_retries=args.retries,
            download_delay=args.delay,
        )
        if approved is None:
            return 3
        metadata, chapters = approved
        txt_path, epub_path = write_final_outputs(destination, metadata, chapters)
        special_count = sum(1 for title, _ in chapters if is_special_chapter_title(title))
        print(f"完成：共 {len(chapters)} 项（数字章节 {len(chapters) - special_count}，番外/彩蛋/序章等 {special_count}）")
        print(f"TXT ：{txt_path}")
        print(f"EPUB：{epub_path}")
        return 0

    if not args.url:
        cli.error("请提供第一章/目录页 URL，或使用 --import-plan 导入已有分章方案。")

    print(f"读取目录页：{args.url}")
    index_html, metadata, links, reply_links = read_directory(
        args.url, args.timeout, args.retries, args.title, args.chapter_link_pattern, args.allow_external_links,
    )
    all_directory_links = list(links)
    if selected is not None:
        links = select_links(links, selected)
    if not links:
        hint = "--chapter-link-pattern '正则'" if not args.chapter_link_pattern else "请检查你提供的正则"
        raise RuntimeError(f"页面正文及跟帖区都没有识别到章节链接。可使用 {hint} 指定匹配条件。")
    is_search_source = is_cool18_search_url(args.url)
    if is_search_source and selected is not None:
        selected_entries = [
            Cool18SearchEntry(
                url=item.url,
                board="",
                subject=item.source_title or item.text,
                posted_at="",
                order=idx,
            )
            for idx, item in enumerate(links)
        ]
        metadata = infer_cool18_search_metadata(selected_entries, args.url, args.title)
    if reply_links:
        print(f"跟帖区识别到 {len(reply_links)} 个作者发布的有效后续正文，已排除其他回复。")
    print(f"识别到 {len(links)} 个正文网页（每页可能包含多章），书名：{metadata.title}")

    downloaded_pages: list[DownloadedPage] = []
    review_reports: list[str] = directory_link_conflict_reports(
        index_html,
        args.url,
    )
    cleanup_candidate_map: dict[str, CleanupCandidate] = {}
    reply_urls = {link.url for link in reply_links}
    excluded_search_keys: set[object] = {
        cool18_thread_key(item.url) or canonical_url(item.url)
        for item in all_directory_links
    }
    queue = list(links)
    position = 0
    while position < len(queue):
        link = queue[position]
        position += 1
        link_label = link.source_title or link.text
        print(f"[{position}/{len(queue)}] {link.text}")
        try:
            if link.post_body:
                # This run just re-read the page. Preserve its explicit breaks and repeated lines.
                downloaded_pages.append(DownloadedPage(link_label, link_label, None, [(link_label, link.post_body)]))
                continue
            page_html = fetch(link.url, args.timeout, args.retries)
            page = PageParser()
            page.feed(page_html)
            if is_search_source and is_cool18_url(link.url):
                if not args.title:
                    metadata.title = preferred_book_title(metadata.title, page.readable_text)
                if not metadata.author:
                    metadata.author = extract_book_author(page.title, page.readable_text)
                if not args.chapter_link_pattern and link.kind != "reply":
                    extra_replies = discover_reply_links(
                        page_html,
                        link.url,
                        args.chapter_link_pattern,
                        args.timeout,
                        args.retries,
                    )
                    new_replies: list[Link] = []
                    for extra in extra_replies:
                        extra_key: object = cool18_thread_key(extra.url) or canonical_url(extra.url)
                        if extra_key in excluded_search_keys:
                            continue
                        excluded_search_keys.add(extra_key)
                        reply_urls.add(extra.url)
                        new_replies.append(extra)
                    if new_replies:
                        queue[position:position] = sort_links(new_replies)
            cleaned_page = analyze_clean_text(
                page.readable_text,
                preserve_cleanup_markers=True,
                deduplicate_adjacent_lines=not is_cool18_url(link.url),
            )
            content = cleaned_page.text
            merge_cleanup_candidates(
                cleanup_candidate_map,
                cleaned_page.cleanup_candidates,
            )
            _, page_author = extract_alicesw_metadata(page_html, link.url)
            if not metadata.author and page_author:
                metadata.author = page_author
            if len(content) < 30:
                raise RuntimeError("正文内容过短，可能被站点拦截或需要调整网页解析规则")
            installment = parse_installment_link(link_label)
            title = normalized_link_chapter_title(
                link_label or page.title or f"第 {position} 章"
            )
            detected_story_label = story_label_from_content(content)
            page_chapters = split_chapters(title, content)
            page_chapters = attach_unassigned_control_markers(
                content,
                page_chapters,
            )
            declared_title = preferred_declared_chapter_title(
                title,
                page.title,
                page_chapters,
            )
            link_declared_span = chapter_span(title)
            effective_declared_span = chapter_span(declared_title)
            if (
                link_declared_span
                and effective_declared_span
                and link_declared_span != effective_declared_span
            ):
                link_span_label = (
                    f"第{link_declared_span[0]}-{link_declared_span[1]}章"
                    if link_declared_span[0] != link_declared_span[1]
                    else f"第{link_declared_span[0]}章"
                )
                effective_label = (
                    f"第{effective_declared_span[0]}-{effective_declared_span[1]}章"
                    if effective_declared_span[0] != effective_declared_span[1]
                    else f"第{effective_declared_span[0]}章"
                )
                review_reports.append(
                    f"目录标注“{link_span_label}”，目标页和正文一致标注“{effective_label}”，"
                    "已采用目标页正文。"
                )
            page_chapters = reconcile_chapter_ranges(
                declared_title,
                page_chapters,
                allow_declared_gap_filling=link.kind != "base",
                correction_reports=review_reports,
            )
            page_chapters = qualify_numbered_special_series(
                link_label,
                page_chapters,
            )
            distinct_special_phases = bool(
                len(page_chapters) >= 2
                and all(
                    re.fullmatch(r"(?:上|中|下)篇", chapter_title)
                    for chapter_title, _ in page_chapters
                )
            )
            merged_special_page = bool(
                is_special_installment(link_label)
                and not distinct_special_phases
                and not is_numbered_chapter_sequence(page_chapters)
                and not is_distinct_numbered_special_series(page_chapters)
            )
            if merged_special_page:
                page_chapters = [
                    merge_special_page(link_label, page_chapters, page.title)
                ]
            is_reply_page = link.kind == "reply" or link.url in reply_urls
            # A reply title is often only an upload-batch label such as
            # （5.1-5.4） or （4上 part.1）. Preserve headings found in its body
            # instead of forcing that navigation label onto the final book.
            page_chapters = align_installment_chapters(
                None if is_reply_page or merged_special_page else installment,
                page_chapters,
            )
            if is_reply_page and not installment:
                page_chapters = [
                    (
                        chapter_title
                        if re.sub(r"\s+", "", chapter_title) == re.sub(r"\s+", "", link_label)
                        else f"{link_label} · {chapter_title}",
                        chapter_content,
                    )
                    for chapter_title, chapter_content in page_chapters
                ]
            collection_label = named_collection_label_from_page(
                page.title,
                metadata.title,
            )
            section_label = (
                detected_story_label
                or collection_label
                or " · ".join(installment.series_path)
                if installment and installment.series_path
                else detected_story_label
                or collection_label
                or page_part_label(page.title, page_chapters)
            )
            default_part_eligible = (
                not installment
                or installment.navigation_only
                or (
                    not installment.series_path
                    and installment.numeric_start is not None
                )
            )
            downloaded_pages.append(
                DownloadedPage(
                    link_label,
                    page.title,
                    section_label,
                    page_chapters,
                    default_part_eligible,
                    bool(collection_label and not detected_story_label),
                )
            )
        except ManualVerificationRequired:
            raise
        except RuntimeError as error:
            print(f"  跳过：{error}", file=sys.stderr)
        if position < len(queue):
            time.sleep(args.delay)
    if not downloaded_pages:
        raise RuntimeError("没有成功下载正文，未生成文件。")
    inherited_story_pages = assign_story_collection_parts(downloaded_pages)
    normalized_story_phases = normalize_story_phase_pages(downloaded_pages)
    inherited_story_subsections = inherit_story_subsections(downloaded_pages)
    normalized_markdown_lines = normalize_markdown_body_markup(downloaded_pages)
    if inherited_story_pages or normalized_story_phases or inherited_story_subsections:
        print(
            "已整理分篇连载："
            f"继承篇名 {inherited_story_pages} 页，"
            f"合并上中下分段 {normalized_story_phases} 页，"
            f"补全跨页小节 {inherited_story_subsections} 项，"
            f"清理 Markdown 标记 {normalized_markdown_lines} 处。"
        )
    corrected_link_numbers = reconcile_continuous_unbranched_link_numbers(
        downloaded_pages
    )
    if corrected_link_numbers:
        print(
            f"根据连续的普通编号链接，修正了 {corrected_link_numbers} 个正文错标章号。"
        )
    if assign_supplementary_collection_parts(downloaded_pages):
        print("检测到正篇、命名番外或相关作品，已分别建立一级分部目录。")
    elif assign_original_continuation_parts(downloaded_pages):
        print("检测到原作与续写，已建立“第1部 原作 / 第2部 续作”两级目录。")
    elif assign_parallel_version_parts(downloaded_pages):
        print("检测到原版、重制版或结局支线，已分别建立一级目录。")

    alias_parts: list[tuple[str, str]] = []
    explicit_parts = {
        normalize_ordinal_numbers(page.part_label)
        for page in downloaded_pages
        if is_ordinal_part_label(page.part_label)
    }
    for page in downloaded_pages:
        if page.part_label:
            alias = page_part_alias(page.page_title)
            if alias:
                alias_parts.append((alias, page.part_label))
    default_part = (
        "第1部"
        if len(explicit_parts) >= 2
        and ("第1部" in explicit_parts or "第2部" in explicit_parts)
        else None
    )

    resolved_pages: list[tuple[DownloadedPage, str | None]] = []
    for page in downloaded_pages:
        part_label = page.part_label
        if not part_label and page.default_part_eligible:
            part_label = next(
                (
                    mapped_part
                    for alias, mapped_part in alias_parts
                    if alias and alias in page.page_title
                ),
                default_part,
            )
        if part_label:
            part_label = normalize_ordinal_numbers(part_label)
        resolved_pages.append((page, part_label))

    parent_units = reliable_link_parent_units(resolved_pages)
    chapters: list[tuple[str, str]] = []
    for page, part_label in resolved_pages:
        if part_label and part_label in parent_units:
            page_chapters = nest_page_under_link_parent(
                page,
                parent_units[part_label],
            )
        else:
            page_chapters = [
                (normalize_ordinal_numbers(title), body)
                for title, body in page.chapters
            ]
        for chapter_title, chapter_content in page_chapters:
            if part_label and not has_hierarchy_prefix(chapter_title, part_label):
                chapter_title = f"{part_label} · {chapter_title}"
            # Avoid repeating a visible H1 immediately below the generated chapter heading.
            content_lines = chapter_content.splitlines()
            if content_lines and re.sub(r"\s+", "", content_lines[0]) == re.sub(r"\s+", "", chapter_title):
                chapter_content = "\n".join(content_lines[1:]).lstrip()
            chapters.append((chapter_title, chapter_content))
    if any(has_part_prefix(title) for title, _ in chapters):
        chapters = sort_downloaded_chapters(chapters)
    chapters = reconcile_cross_page_overlaps(chapters)
    chapters, duplicate_count = deduplicate_overlapping_chapters(chapters)
    if duplicate_count:
        print(f"已合并或移除 {duplicate_count} 个重叠章节条目。")
    chapters = [
        (normalize_chapter_title_spacing(title), mark_forum_edits(body, cleanup_candidate_map))
        for title, body in chapters
    ]
    review_reports.extend(chapter_gap_reports(chapters))
    review_reports = list(dict.fromkeys(review_reports))
    inferred_status = infer_completion_status(
        metadata.title,
        "",
        links=queue,
        chapters=chapters,
        page_titles=(page.page_title for page in downloaded_pages),
    )
    if normalize_completion_status(metadata.status) == "unknown" or inferred_status == "completed":
        metadata.status = inferred_status

    approved = review_before_export(
        destination,
        metadata,
        chapters,
        auto_accept=args.yes,
        source_chapters=chapters,
        location_reports=review_reports,
        cleanup_candidates=list(cleanup_candidate_map.values()),
        download_timeout=args.timeout,
        download_retries=args.retries,
        download_delay=args.delay,
    )
    if approved is None:
        return 3
    metadata, chapters = approved
    txt_path, epub_path = write_final_outputs(destination, metadata, chapters)
    special_count = sum(1 for title, _ in chapters if is_special_chapter_title(title))
    numbered_count = len(chapters) - special_count
    print(
        f"完成：共 {len(chapters)} 项（数字章节 {numbered_count}，"
        f"番外/彩蛋/序章等 {special_count}；来自 {len(queue)} 个网页）"
    )
    print(f"TXT ：{txt_path}")
    print(f"EPUB：{epub_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        raise SystemExit(130)
    except RuntimeError as error:
        print(f"错误：{error}", file=sys.stderr)
        raise SystemExit(1)
