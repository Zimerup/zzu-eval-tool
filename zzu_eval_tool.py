# -*- coding: utf-8 -*-
"""郑州大学教学评价自动填写工具（GUI + CDP 驱动本机 Edge / Chrome）。"""

import base64
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

BASE_URL = "https://jxpj.v.zzu.edu.cn/"
TASK_HASH = "#/my-task/main/UnFinished"
DEFAULT_COMMENT = "老师授课认真负责，课堂内容充实，讲解清晰易懂，课堂氛围很好，我收获很大，非常满意。"

# 自绘复选框图标（18x18 PNG，透明底）：避免 clam 主题默认用 ✗ 表示“已勾选”的反直觉显示
CB_UNCHECKED_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAABkAAAASCAIAAAAhTOL3AAABjklEQVR4nN2U20sCQRTG55zZVUo0KYuIyozS0q5G14eov7nLo/gHZAkbdiHCJJKw0MoLRs0Xq3SxZjOipz72ZWfP/M6c7+wZAiCEAEBEop0gxDdBxhvo6rponebuyzUmgr3rTQTA7TKmwsOjQ32AcEpKSikiypxdbiVSfq+n2+9pHLQ1iES5Us8Xiqvz4Y3laGNFwzOIKF8obSdSSzNj64uTUrK+OsA6ze0m0z5vx0JsVOuJvdM6vvB5OzdXYlIyHCSEmIkEY+OD6Uz2WSltPptVKlcDfi9ejdMKsL/2B7qqtbpS+kbZLEmkgLZdJCInyjvri9e/FP8R5/+w0JYFgPkHwwhI5q9T0TKPbpd5W3xopoXSxZKAABOXHiqmKZ1+C/tc05FgvlCyTnJMxKx7iCTz9c3dQSYbj4YMyUqX0gAQGuxdi4d3kvvZy0Jfj09bxH25mj66CA4E5qIjTp7Y90lzdPYOz62TXLVWb5Tw+c4xTTk7MRKPhUxDOvllx318f3x8Iv7cMAghJUtu0/QXU9vJZCt4woMAAAAASUVORK5CYII="
)
CB_CHECKED_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAABkAAAASCAIAAAAhTOL3AAACpUlEQVR4nIWUXUgUURTHz7kzOzuzu7ObaUj1GD30IoVPfRCFFCI9CBLSg4UkYVEYQRhFRQ9RUVAgVIoG1UtYgkSkvWZRkL301MeD0AekFmr7MTs7c8+JO7OYH7N2GIaZuff+7v/8556DzAwARCAE/DeYAbHiqK5ArEBvP3pDr4uTM6Rras3CIAbLwOZt8cb6+Ao4lJKFgMGXxa7eLBFrGi4BqUkICFDyubMpcaktBcHeEbqEgHefva7erG2hriGxWvYvKVCvDOC4nEmKnqeF9TWisykhCbRlOPXh8ViRiGMa+FIZJxdcROAH962bDEmQTuCTMdf1onWpbz9nSAsURcjWYDZH3fuTj85kzh9IuT7MFahYYiWWo1jzZguxaENdg7k8764zDjaY4SgETlXyXv3HEEQMOUc9JU01VwhwXFhXLXqOpWM69r9wLj7MpSwkGQ0q65qPq+32tcO247ImQEpg4LvH07WrxOi4e+GBAoV/o1IoXUJg3uGGzUZbkMvXKXljKJ8y8XqHXb8x9mHCPz2QswwUGOHRUhYRJy18/8XrH3U6Gq2zrcnpObItbN1p/s7SiTt/ZnLqlVYElVmhlQzQfS87MSkvH0rdPGJLUipO9WU/fZfVNnqybHnlEgr8Cs8nAtRWid7nhXP3cwDqKF4ZzI+Mu6sD0HwQV8xU6TINpKBQfAlrMqJvxKlK4Ya1+sCok0kKSYsWxGMY0yuzWnaYQ6+KACiE2rYmjbeGC8Rgm4gYlFGQmKHD1CydbE4k4hhdQ0SwZ4txdF/ixy9yXPZ8KHpgxjARV6m5PpR88HwoefxtmnbVGe17LdVXomxDYtXBBMLtZ4XhN+5sjsSyicRsxrBlu9nRaCVN1Ugijz6GvTAcJlLlplhL+xebBlpGcFYr96+/9t48TfoTGXQAAAAASUVORK5CYII="
)
EVAL_BTN_TEXTS = {"评价", "去评价", "继续评价", "开始评价", "继续作答"}


# ---------- 页面内执行的 JS ----------

JS_TAG_EVAL_BUTTONS = r"""
(allowedTexts) => {
    function norm(s) { return (s || '').replace(/\s+/g, '').replace(/\u00a0/g, ''); }
    const allowed = new Set(allowedTexts.map(norm));
    document.querySelectorAll('[data-zzu-btn-idx]').forEach(e => e.removeAttribute('data-zzu-btn-idx'));
    function isVisible(el) {
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    }
    // 注意：真实平台里“评价”是可点击的 span（onClick），不是 button/a，必须把 span 也纳入扫描
    const candidates = Array.from(document.querySelectorAll('button, a, [role="button"], span'));
    const found = [];
    for (const el of candidates) {
        if (!isVisible(el)) continue;
        const txt = norm(el.innerText || el.textContent);
        if (!allowed.has(txt)) continue;
        // 只取最内层元素，避免 span 与外层 button 重复计数
        if (Array.from(el.querySelectorAll('span,button,a')).some(c => norm(c.innerText || c.textContent) === txt)) continue;
        const st = window.getComputedStyle(el);
        // 跳过禁用/灰色不可点的“评价”（例如未选评价等级时的灰色 span）
        if (el.disabled || el.classList.contains('ant-btn-disabled') || el.getAttribute('aria-disabled') === 'true') continue;
        if (st.cursor === 'not-allowed' || /disable/i.test(el.className || '')) continue;
        const row = el.closest('tr') || el.closest('[class*="card"]') || el.closest('[class*="item"]') || el.parentElement;
        const rowText = (row ? row.innerText : el.parentElement.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 160);
        // 跳过已完成/已评价所在行（避免在混合列表里点已完成项）
        // 注意：未完成任务的“任务进度”列可能显示“已完成 0/2”这类进度，不能误判为已完成
        const hasProgress = /\d+\s*\/\s*\d+/.test(rowText);
        // “已完成 10/10”这类分子等于分母的进度表示该项已全部评完
        const prog = rowText.match(/已完成\s*(\d+)\s*\/\s*(\d+)/);
        const progDone = !!(prog && prog[1] === prog[2]);
        const doneRow = progDone || (/(已完成|已评价|已提交)/.test(rowText) && !/(未完成|待评价)/.test(rowText) && !hasProgress);
        if (doneRow) continue;
        const idx = found.length;
        el.setAttribute('data-zzu-btn-idx', String(idx));
        found.push({ idx, text: txt, info: rowText });
    }
    return found;
}
"""

JS_COUNT_BLOCKED_EVAL = r"""
() => {
    function norm(s) { return (s || '').replace(/\s+/g, ''); }
    let blocked = 0;
    for (const el of document.querySelectorAll('span, button, a')) {
        if (norm(el.innerText || el.textContent) !== '评价') continue;
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') continue;
        const r = el.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) continue;
        if (Array.from(el.querySelectorAll('span,button,a')).some(c => norm(c.innerText || c.textContent) === '评价')) continue;
        if (st.cursor === 'not-allowed' || st.color === 'rgb(147, 152, 158)' || /disable/i.test(el.className || '')) blocked++;
    }
    return blocked;
}
"""

JS_LIST_DONE_STATE = r"""
() => {
    const bodyText = (document.body.innerText || '').replace(/\s+/g, ' ');
    const empty = /暂无数据|暂无待评价|没有待评价|暂无任务|暂无评价任务/.test(bodyText);
    // 汇总页面上所有“已完成 x/y”进度
    const progs = [];
    for (const m of bodyText.matchAll(/已完成\s*(\d+)\s*\/\s*(\d+)/g)) {
        progs.push([parseInt(m[1], 10), parseInt(m[2], 10)]);
    }
    const allProgDone = progs.length > 0 && progs.every(p => p[0] === p[1] && p[1] > 0);
    // 仍可点击的“评价”入口数量（灰色不可点的不算）
    let clickable = 0;
    for (const el of document.querySelectorAll('button, a, [role="button"], span')) {
        const t = (el.innerText || '').replace(/\s+/g, '');
        if (t !== '评价') continue;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') continue;
        const r = el.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) continue;
        if (st.cursor === 'not-allowed' || /disable/i.test(el.className || '')) continue;
        if (Array.from(el.querySelectorAll('span,button,a')).some(c => (c.innerText || '').replace(/\s+/g, '') === '评价')) continue;
        clickable++;
    }
    return { empty: empty, allProgDone: allProgDone, clickable: clickable, progs: progs };
}
"""

JS_COUNT_QUESTIONNAIRE = r"""
() => {
    const visible = el => {
        if (!el) return false;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    const radios = Array.from(document.querySelectorAll('.ant-radio-group')).filter(visible).length;
    const nativeRadios = Array.from(document.querySelectorAll('input[type="radio"]')).filter(visible).length;
    const tas = Array.from(document.querySelectorAll('textarea')).filter(el => visible(el) && !el.disabled && !el.readOnly).length;
    const submitBtns = Array.from(document.querySelectorAll('button')).filter(b => {
        if (!visible(b) || b.disabled) return false;
        const t = (b.innerText || '').trim();
        return /^(提交|提交问卷|提交评价|修改并提交|下一页|下一位.*)$/.test(t);
    }).map(b => (b.innerText || '').trim());
    const hasSubmitArea = !!document.querySelector('[class*="submitContext"]');
    return { radios, nativeRadios, textareas: tas, submitBtns, hasSubmitArea, url: location.href };
}
"""

JS_TAG_FOOTER_BUTTONS = r"""
(regexSource) => {
    function norm(s) { return (s || '').replace(/\s+/g, '').replace(/\u00a0/g, ''); }
    let re;
    try { re = new RegExp(regexSource); } catch (e) { return []; }
    document.querySelectorAll('[data-zzu-footer]').forEach(e => e.removeAttribute('data-zzu-footer'));
    const els = Array.from(document.querySelectorAll('button, a, [role="button"], span'));
    const out = [];
    for (const el of els) {
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') continue;
        const r = el.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) continue;
        const txt = norm(el.innerText || el.textContent);
        if (!txt || txt.length > 24 || !re.test(txt)) continue;
        if (Array.from(el.querySelectorAll('span,button,a')).some(c => norm(c.innerText || c.textContent) === txt)) continue;
        if (el.disabled || el.classList.contains('ant-btn-disabled') || el.getAttribute('aria-disabled') === 'true' || st.cursor === 'not-allowed') continue;
        const idx = out.length;
        el.setAttribute('data-zzu-footer', String(idx));
        out.push({ idx, text: txt });
    }
    return out;
}
"""

JS_DISMISS_INFO_MODALS = r"""
() => {
    const visible = el => {
        if (!el) return false;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    const clicked = [];
    for (const m of Array.from(document.querySelectorAll('.ant-modal')).filter(visible)) {
        const cands = Array.from(m.querySelectorAll('button, a, span')).filter(el => {
            if (!visible(el)) return false;
            const t = (el.innerText || '').replace(/\s+/g, '');
            return t === '我知道了' || t === '知道了';
        });
        const inner = cands.find(el => !Array.from(el.querySelectorAll('span,button,a')).some(c => (c.innerText || '').replace(/\s+/g, '') === (el.innerText || '').replace(/\s+/g, '')));
        if (inner) {
            inner.click();
            clicked.push((inner.innerText || '').trim());
        }
    }
    return clicked;
}
"""

JS_TAG_RADIO_TARGETS = r"""
(targetText) => {
    function norm(s) { return (s || '').replace(/\s+/g, ''); }
    function isVisible(el) { return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length); }
    const target = norm(targetText);
    document.querySelectorAll('[data-zzu-radio]').forEach(e => e.removeAttribute('data-zzu-radio'));
    let totalGroups = 0, tagged = 0;
    const groups = Array.from(document.querySelectorAll('.ant-radio-group')).filter(isVisible);
    const handledInputs = new Set();
    for (const g of groups) {
        const labels = Array.from(g.querySelectorAll('label.ant-radio-wrapper')).filter(isVisible);
        if (!labels.length) continue;
        totalGroups++;
        let best = labels.find(l => norm(l.innerText) === target);
        if (!best) best = labels.find(l => norm(l.innerText).includes(target));
        if (best && !best.classList.contains('ant-radio-wrapper-disabled') && !best.querySelector('input:disabled')) {
            best.setAttribute('data-zzu-radio', '1');
            labels.forEach(l => { const i = l.querySelector('input'); if (i) handledInputs.add(i); });
            tagged++;
        }
    }
    // 兜底：非 AntD Radio.Group 的原生单选框，按 name 分组
    const nativeGroups = {};
    for (const inp of document.querySelectorAll('input[type="radio"]')) {
        if (!isVisible(inp) || inp.disabled || handledInputs.has(inp)) continue;
        const name = inp.name || inp.getAttribute('name');
        if (!name) continue;
        (nativeGroups[name] = nativeGroups[name] || []).push(inp);
    }
    for (const name of Object.keys(nativeGroups)) {
        const inputs = nativeGroups[name];
        totalGroups++;
        const pickLabel = inp => {
            const wrap = inp.closest('label') || document.querySelector(`label[for="${inp.id}"]`) || inp.parentElement;
            return wrap;
        };
        let best = inputs.find(i => norm(pickLabel(i).innerText || i.value).includes(target));
        if (best) {
            const lbl = pickLabel(best);
            const clickTarget = (lbl && lbl.tagName === 'LABEL') ? lbl : best;
            clickTarget.setAttribute('data-zzu-radio', '1');
            tagged++;
        }
    }
    return { totalGroups, tagged };
}
"""

JS_CLICK_TAGGED_RADIOS = r"""
() => {
    const els = Array.from(document.querySelectorAll('[data-zzu-radio="1"]'));
    els.forEach(el => el.click());
    return els.length;
}
"""

JS_UNCHECKED_GROUPS = r"""
() => {
    const isVisible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    const groups = Array.from(document.querySelectorAll('.ant-radio-group')).filter(isVisible);
    let unchecked = 0;
    for (const g of groups) {
        const checked = g.querySelector('label.ant-radio-wrapper-checked') || g.querySelector('input[type="radio"]:checked');
        if (!checked) unchecked++;
    }
    return unchecked;
}
"""

JS_TAG_TEXTAREAS = r"""
() => {
    function norm(s) { return (s || '').replace(/\s+/g, ''); }
    const isVisible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    document.querySelectorAll('[data-zzu-ta]').forEach(e => e.removeAttribute('data-zzu-ta'));
    const tas = Array.from(document.querySelectorAll('textarea')).filter(el => isVisible(el) && !el.disabled && !el.readOnly);
    const items = [];
    tas.forEach((ta, i) => {
        const block = ta.closest('[class*="subjectItem"]') || ta.closest('.ant-form-item') || ta.parentElement.parentElement;
        const titleEl = block ? block.querySelector('[class*="title"]') : null;
        const title = titleEl ? norm(titleEl.innerText) : (block ? norm(block.innerText).slice(0, 40) : '');
        const isSuggest = /(建议|意见|想法|感受)/.test(title);
        ta.setAttribute('data-zzu-ta', isSuggest ? 'suggestion' : 'other');
        items.push({ idx: i, kind: isSuggest ? 'suggestion' : 'other', title, current: ta.value || '' });
    });
    return items;
}
"""

JS_FILL_TEXTAREA_FALLBACK = r"""
({ selector, text }) => {
    const ta = document.querySelector(selector);
    if (!ta) return false;
    const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
    setter.call(ta, text);
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    ta.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
}
"""

JS_HANDLE_MODALS = r"""
({ comment }) => {
    const isVisible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    const modals = Array.from(document.querySelectorAll('.ant-modal, .ant-modal-confirm, .el-message-box, [role="dialog"]')).filter(isVisible);
    for (const m of modals) {
        const style = window.getComputedStyle(m);
        if (style.display === 'none' || style.visibility === 'hidden') continue;
        const tas = Array.from(m.querySelectorAll('textarea')).filter(t => isVisible(t) && !t.disabled && !t.value.trim());
        for (const ta of tas) {
            const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
            setter.call(ta, comment);
            ta.dispatchEvent(new Event('input', { bubbles: true }));
            ta.dispatchEvent(new Event('change', { bubbles: true }));
        }
        const footer = m.querySelector('.ant-modal-footer, .el-message-box__btns') || m;
        const btns = Array.from(footer.querySelectorAll('button')).filter(b => isVisible(b) && !b.disabled);
        const norm = s => (s || '').replace(/\s+/g, '');
        // 提交成功弹窗里通常有“下一门课程”：优先点它，直接进入下一份问卷，避免退回列表重选课程
        const nextBtn = btns.find(b => /^(下一门课程|下一课程|下一份|下一位教师|下一位老师|继续评价|下一位)$/.test(norm(b.innerText)));
        if (nextBtn) {
            nextBtn.click();
            return {
                clicked: (nextBtn.innerText || '').trim(),
                text: (m.innerText || '').replace(/\s+/g, ' ').slice(0, 80),
                isNext: true
            };
        }
        const okBtn = btns.find(b => /^(确\s*定|确\s*认|提\s*交|继\s*续|是)$/.test((b.innerText || '').trim())) ||
                      btns.find(b => b.classList.contains('ant-btn-primary')) || btns[0];
        if (okBtn) {
            okBtn.click();
            return {
                clicked: (okBtn.innerText || '').trim(),
                text: (m.innerText || '').replace(/\s+/g, ' ').slice(0, 80),
                isNext: false
            };
        }
    }
    return null;
}
"""

JS_SCROLL_LIST = r"""
() => {
    window.scrollTo(0, document.body.scrollHeight);
    document.querySelectorAll('.ant-table-body, .ant-layout-content, [class*="content"], [class*="list"]').forEach(el => {
        if (el.scrollHeight > el.clientHeight) el.scrollTop = el.scrollHeight;
    });
}
"""

JS_CLICK_ALL_TAB = r"""
() => {
    const els = Array.from(document.querySelectorAll('.ant-tabs-tab, [role="tab"], button, a, span'));
    const t = els.find(e => (e.innerText || '').trim() === '全部' && e.offsetParent !== null);
    if (t) {
        const active = t.closest('.ant-tabs-tab-active') || (t.classList && t.classList.contains('active'));
        if (!active) t.click();
        return true;
    }
    return false;
}
"""

JS_DETECT_CAPTCHA = r"""
() => {
    document.querySelectorAll('[data-zzu-cap-input]').forEach(e => e.removeAttribute('data-zzu-cap-input'));
    document.querySelectorAll('[data-zzu-cap-btn]').forEach(e => e.removeAttribute('data-zzu-cap-btn'));
    function isVisible(el) {
        if (!el) return false;
        const s = window.getComputedStyle(el);
        if (s.display === 'none' || s.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        return !!(r.width && r.height);
    }
    function norm(s) { return (s || '').replace(/\s+/g, ''); }
    // 1. CAS「安全验证」弹窗（图形验证码 / 手机短信验证 / 动态码等，输入框可能要点“获取验证码”后才出现）
    const dlg = Array.from(document.querySelectorAll('.captcha-dialog-wrapper')).find(d => isVisible(d));
    if (dlg) {
        const dlgText = (dlg.innerText || '').replace(/\s+/g, ' ').trim();
        const inp = Array.from(dlg.querySelectorAll('input')).find(i => isVisible(i) && i.type !== 'hidden' && !i.disabled) || null;
        if (inp) inp.setAttribute('data-zzu-cap-input', '1');
        const btns = Array.from(dlg.querySelectorAll('button')).filter(isVisible);
        let sendBtn = btns.find(b => /获取验证码|发送验证码|重新获取|重发验证码|发送短信/.test(norm(b.innerText)));
        if (!sendBtn) sendBtn = btns.find(b => /获取验证码|发送验证码|重新获取|重发验证码/.test(norm(b.innerText)));
        if (sendBtn) sendBtn.setAttribute('data-zzu-cap-btn', 'send');
        let okBtn = btns.find(b => /^(确定|确认|提交|验证|下一步)$/.test(norm(b.innerText)));
        if (!okBtn) okBtn = btns.find(b => /^(确定|确认|提交|验证|下一步)$/.test(norm(b.innerText)));
        if (okBtn) okBtn.setAttribute('data-zzu-cap-btn', 'ok');
        const img = dlg.querySelector('img');
        const tipEl = dlg.querySelector('.captcha-tip');
        const tip = (tipEl && tipEl.innerText) || dlgText.slice(0, 60) || '安全验证';
        return {
            found: true,
            kind: 'dialog',
            tip: tip,
            imgSrc: (img && isVisible(img)) ? img.getAttribute('src') : '',
            hasInput: !!inp,
            hasSendBtn: !!sendBtn,
            hasOkBtn: !!okBtn
        };
    }
    // 1b. 统一身份认证「安全验证」弹窗（Element-UI，如“使用安全手机验证”短信验证码 / 扫码等）
    const elDlg = Array.from(document.querySelectorAll('.el-dialog__wrapper')).find(d => isVisible(d) && /安全验证/.test(d.innerText || ''));
    if (elDlg) {
        const dlgText = (elDlg.innerText || '').replace(/\s+/g, ' ').trim();
        const inp = Array.from(elDlg.querySelectorAll('input')).find(i => isVisible(i) && i.type !== 'hidden' && !i.disabled) || null;
        if (inp) inp.setAttribute('data-zzu-cap-input', '1');
        const btns = Array.from(elDlg.querySelectorAll('button')).filter(isVisible);
        let sendBtn = btns.find(b => /获取验证码|发送验证码|重新获取|重发验证码|发送短信/.test(norm(b.innerText)));
        if (sendBtn) sendBtn.setAttribute('data-zzu-cap-btn', 'send');
        let okBtn = btns.find(b => /^(确定|确认|提交|验证|下一步)$/.test(norm(b.innerText)));
        if (okBtn) okBtn.setAttribute('data-zzu-cap-btn', 'ok');
        const isPhone = /安全手机|获取验证码|手机验证/.test(dlgText);
        return {
            found: true,
            kind: 'el-dialog',
            tip: isPhone ? '安全验证：使用安全手机验证' : '安全验证',
            imgSrc: '',
            hasInput: !!inp,
            hasSendBtn: !!sendBtn,
            hasOkBtn: !!okBtn,
            isPhone: isPhone
        };
    }
    // 2. 页面内联验证码 / 短信动态码 / MFA 验证码输入框
    const sels = ['input[placeholder*="验证码"]', 'input[placeholder*="动态密码"]', 'input[placeholder*="短信"]', 'input[name="captcha"]', 'input#captcha'];
    for (const sel of sels) {
        for (const el of document.querySelectorAll(sel)) {
            if (isVisible(el) && el.type !== 'hidden' && el.type !== 'password' && !el.disabled) {
                el.setAttribute('data-zzu-cap-input', '1');
                const img = document.querySelector('img[src*="captcha"]');
                return {
                    found: true,
                    kind: 'inline',
                    tip: el.placeholder || '请输入验证码',
                    imgSrc: (img && isVisible(img)) ? img.getAttribute('src') : '',
                    hasInput: true,
                    hasSendBtn: false,
                    hasOkBtn: false
                };
            }
        }
    }
    return { found: false };
}
"""

JS_COLLECT_MESSAGES = r"""
() => {
    const out = [];
    document.querySelectorAll('.ant-message-notice, .ant-notification-notice').forEach(el => {
        const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
        if (t) out.push(t);
    });
    return Array.from(new Set(out));
}
"""

JS_QUESTIONNAIRE_STATE = r"""
() => {
    function norm(s) { return (s || '').replace(/\s+/g, '').replace(/\u00a0/g, ''); }
    const bodyText = document.body.innerText || '';
    let successToast = false;
    let warning = '';
    document.querySelectorAll('.ant-message-notice, .ant-notification-notice').forEach(el => {
        const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
        if (/提交成功|评价成功/.test(t)) successToast = true;
        if (/相同选项|满分|认真作答|不允许|不能为空|失败|禁止/.test(t)) warning = t;
    });
    const savedText = /答题结果入库中/.test(bodyText);
    const hasEnabledSubmit = Array.from(document.querySelectorAll('button')).some(b => {
        if (b.disabled) return false;
        const r = b.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) return false;
        return /^(提交|提交问卷|提交评价|修改并提交)$/.test(norm(b.innerText));
    });
    return { successToast, savedText, warning, hasEnabledSubmit, url: location.href };
}
"""

JS_DOWNGRADE_ONE_GROUP = r"""
({ targetText, indexFromEnd }) => {
    function norm(s) { return (s || '').replace(/\s+/g, ''); }
    function isVisible(el) {
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    }
    const target = norm(targetText);
    const groups = Array.from(document.querySelectorAll('.ant-radio-group')).filter(isVisible);
    const matched = [];
    groups.forEach((g, gi) => {
        const checked = g.querySelector('label.ant-radio-wrapper-checked');
        if (checked && norm(checked.innerText) === target) matched.push({ g, gi, checked });
    });
    if (!matched.length) return null;
    const pick = matched[matched.length - 1 - indexFromEnd];
    if (!pick) return null;
    const labels = Array.from(pick.g.querySelectorAll('label.ant-radio-wrapper')).filter(isVisible);
    // 优先选“同意”等次优选项；找不到则退而取目标选项的前一个选项
    let alt = labels.find(l => norm(l.innerText) === '同意');
    if (!alt) alt = labels.find(l => /同意/.test(norm(l.innerText)) && !/不同意/.test(norm(l.innerText)) && norm(l.innerText) !== target);
    if (!alt) {
        const idx = labels.indexOf(pick.checked);
        if (idx > 0) alt = labels[idx - 1];
    }
    if (!alt) return null;
    alt.click();
    return { groupIndex: pick.gi + 1, newText: (alt.innerText || '').trim() };
}
"""


class LoginAbort(RuntimeError):
    """登录被平台明确拒绝（账号/密码错误、账号锁定等），需终止流程不再重试。"""
    pass


BROWSER_MARK_TITLE = "ZZU-EVAL-BROWSER"


def _enable_dpi_awareness():
    """让本进程与 Edge/Chrome 使用同一套物理像素坐标系。

    默认 DPI 不敏感的 Tk 进程在 125%/150% 缩放的电脑上嵌入 DPI 敏感的 Chromium 窗口时，
    两边的坐标会被系统虚拟化缩放，导致内嵌浏览器只按原始大小显示在左上角、无法铺满容器。
    """
    try:
        import ctypes

        user32 = ctypes.windll.user32
        try:
            # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
            ctx = ctypes.c_void_p(-4 & ((1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1))
            if user32.SetProcessDpiAwarenessContext(ctx):
                return True
        except Exception:
            pass
        try:
            if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
                return True
        except Exception:
            pass
        try:
            if user32.SetProcessDPIAware():
                return True
        except Exception:
            pass
    except Exception:
        pass
    return False


def _dpi_scale():
    """当前系统 DPI 相对 96 的缩放倍数（用于按比例放大窗口尺寸）。"""
    try:
        import ctypes

        dpi = ctypes.windll.user32.GetDpiForSystem()
        if dpi and dpi > 0:
            return max(1.0, min(3.0, dpi / 96.0))
    except Exception:
        pass
    return 1.0


def _win32_api():
    """返回声明好 argtypes 的 user32，避免 64 位下 HWND 被截断。"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.SetParent.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.BOOL]
    user32.MoveWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    return user32


def _win32_find_window(title_kw, timeout=12.0, interval=0.4):
    """按标题关键字查找可见的 Chromium 顶层窗口，返回 HWND（int）或 None。"""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = _win32_api()
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        hits = []

        def _cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            if cls.value != "Chrome_WidgetWin_1":
                return True
            txt = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, txt, 512)
            if title_kw in txt.value:
                hits.append(hwnd)
            return True

        cb = WNDENUMPROC(_cb)
        deadline = time.time() + timeout
        while time.time() < deadline:
            del hits[:]
            user32.EnumWindows(cb, 0)
            if hits:
                return hits[0]
            time.sleep(interval)
    except Exception:
        return None
    return None


def _win32_fit_child(hwnd, parent_hwnd):
    """把子窗口铺满父窗口客户区。"""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = _win32_api()
        rect = wintypes.RECT()
        if not user32.GetClientRect(parent_hwnd, ctypes.byref(rect)):
            return
        w = max(200, rect.right - rect.left)
        h = max(150, rect.bottom - rect.top)
        user32.MoveWindow(hwnd, 0, 0, w, h, True)
    except Exception:
        pass


def _win32_ensure_fit(hwnd, parent_hwnd):
    """仅当内嵌浏览器窗口和容器尺寸不一致时才重新铺满（定时自愈用）。"""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = _win32_api()
        pr = wintypes.RECT()
        cr = wintypes.RECT()
        wr = wintypes.RECT()
        if not user32.GetClientRect(parent_hwnd, ctypes.byref(pr)):
            return
        if not user32.GetClientRect(hwnd, ctypes.byref(cr)):
            return
        if not user32.GetWindowRect(hwnd, ctypes.byref(wr)):
            return
        pw = max(200, pr.right - pr.left)
        ph = max(150, pr.bottom - pr.top)
        ww = wr.right - wr.left
        wh = wr.bottom - wr.top
        cw = cr.right - cr.left
        ch = cr.bottom - cr.top
        if abs(ww - pw) > 4 or abs(wh - ph) > 4 or abs(cw - pw) > 4 or abs(ch - ph) > 4:
            user32.MoveWindow(hwnd, 0, 0, pw, ph, True)
    except Exception:
        pass


def _win32_embed_window(hwnd, parent_hwnd):
    """把 Chromium 顶层窗口改造成 parent_hwnd 的子窗口。成功返回 True。"""
    try:
        import ctypes

        user32 = _win32_api()
        GWL_STYLE = -16
        WS_CHILD = 0x40000000
        WS_VISIBLE = 0x10000000
        WS_POPUP = 0x80000000
        WS_CAPTION = 0x00C00000
        WS_THICKFRAME = 0x00040000
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        style = get_long(hwnd, GWL_STYLE)
        new_style = (style & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME)) | WS_CHILD | WS_VISIBLE
        set_long(hwnd, GWL_STYLE, new_style)
        user32.SetParent(hwnd, parent_hwnd)
        if user32.GetParent(hwnd) != parent_hwnd:
            return False
        _win32_fit_child(hwnd, parent_hwnd)
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        return True
    except Exception:
        return False


def _win32_is_hung(hwnd):
    """判断窗口是否已无响应（只查询窗口状态，不会像 SendMessage 那样阻塞）。"""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.IsHungAppWindow.argtypes = [wintypes.HWND]
        user32.IsHungAppWindow.restype = wintypes.BOOL
        return bool(user32.IsHungAppWindow(hwnd))
    except Exception:
        return False


def _win32_detach_window(hwnd):
    """把嵌入的浏览器窗口还原成普通独立窗口（用于内嵌后无响应时自救）。"""
    try:
        user32 = _win32_api()
        GWL_STYLE = -16
        WS_CHILD = 0x40000000
        WS_VISIBLE = 0x10000000
        WS_OVERLAPPEDWINDOW = 0x00CF0000
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        style = get_long(hwnd, GWL_STYLE)
        set_long(hwnd, GWL_STYLE, (style & ~WS_CHILD) | WS_OVERLAPPEDWINDOW | WS_VISIBLE)
        user32.SetParent(hwnd, None)
        user32.MoveWindow(hwnd, 80, 60, 1120, 800, True)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        return True
    except Exception:
        return False


class _Win32TaskQueue(threading.Thread):
    """串行执行跨进程窗口操作的后台线程。

    Windows 上 MoveWindow/SetParent 对别的进程窗口是同步调用，对方窗口一旦卡住，
    调用方线程就会被永久阻塞。所以这些调用绝不能放在 Tk 主线程里做。
    """

    def __init__(self):
        super().__init__(daemon=True)
        self._q = queue.Queue()

    def submit(self, fn, *args):
        self._q.put((fn, args))

    def run(self):
        while True:
            fn, args = self._q.get()
            try:
                fn(*args)
            except Exception:
                pass


_win32_tasks = None
_win32_tasks_lock = threading.Lock()


def _win32_async(fn, *args):
    """把窗口操作投递到后台线程，调用方立即返回，绝不阻塞界面。"""
    global _win32_tasks
    with _win32_tasks_lock:
        if _win32_tasks is None or not _win32_tasks.is_alive():
            _win32_tasks = _Win32TaskQueue()
            _win32_tasks.start()
        tasks = _win32_tasks
    tasks.submit(fn, *args)


class EvalWorker(threading.Thread):
    """在后台线程中运行 Playwright，通过回调把日志/状态发给 GUI。"""

    def __init__(self, username, password, comment, option_text, auto_submit, log_cb, status_cb, done_cb, extra_cb=None,
                 embed_parent_hwnd=None):
        super().__init__(daemon=True)
        self.username = username
        self.password = password
        self.comment = comment
        self.option_text = option_text
        self.auto_submit = auto_submit
        self.log_cb = log_cb
        self.status_cb = status_cb
        self.done_cb = done_cb
        self.extra_cb = extra_cb or (lambda kind, payload: None)
        self.stop_event = threading.Event()
        self.resume_event = threading.Event()
        self.cap_lock = threading.Lock()
        self.pending_captcha = None
        self.captcha_refresh_flag = False
        self.send_code_flag = False
        self.alert_title = None  # 需要弹窗提醒的错误标题（如“登录失败”）
        self.embed_parent_hwnd = embed_parent_hwnd  # 非空则把浏览器窗口嵌入该容器
        self.embedded_hwnd = None
        self.browser = None
        self.context = None
        self.pw = None
        self.pages = []

    def submit_captcha(self, code):
        with self.cap_lock:
            self.pending_captcha = code

    def refresh_captcha(self):
        self.captcha_refresh_flag = True

    def send_code(self):
        """请求在浏览器安全验证弹窗中点击“获取验证码/发送验证码”。"""
        self.send_code_flag = True

    def stop(self):
        self.stop_event.set()
        self.resume_event.set()

    def resume_manual(self):
        self.resume_event.set()

    def close_browser(self):
        try:
            if self.browser:
                self.browser.close()
        except Exception:
            pass
        self.browser = None
        self.context = None
        self.pw = None

    def _sleep(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return
            time.sleep(min(0.3, max(0.05, end - time.time())))

    def _launch_browser(self):
        from cdp_driver import CDPBrowser

        # 不用 --start-maximized：最大化会整屏遮住工具窗口
        if self.embed_parent_hwnd:
            win_args = ["--window-position=0,0", "--window-size=1200,860"]
        else:
            win_args = ["--window-position=60,30", "--window-size=1280,880"]
        last_err = None
        try:
            self.browser = CDPBrowser(window_args=win_args).start()
        except Exception as e:
            last_err = e
            self.browser = None
        if not self.browser:
            raise RuntimeError(f"未能启动 Edge/Chrome 浏览器：{last_err}")
        self.context = None
        self.pages = self.browser.pages
        if not self.pages:
            raise RuntimeError("Edge/Chrome 已启动但没有可用页面。")
        page = self.pages[0]
        if self.embed_parent_hwnd:
            self._embed_browser_window(page)
        return page

    def _embed_browser_window(self, page):
        """把浏览器窗口嵌入工具界面容器；失败则退回独立窗口。"""
        try:
            page.set_content(
                "<html><head><meta charset='utf-8'><title>" + BROWSER_MARK_TITLE + "</title></head>"
                "<body style=\"font-family:'Microsoft YaHei',sans-serif;padding:28px;color:#555\">"
                "浏览器启动中，即将打开郑州大学教学评价页面…</body></html>"
            )
        except Exception:
            pass
        hwnd = _win32_find_window(BROWSER_MARK_TITLE, timeout=12)
        if not hwnd:
            self.log_cb("未能定位浏览器窗口，已改为独立窗口显示（已取消全屏，不会再挡住工具窗口）。")
            self.extra_cb("embed_failed", "未找到浏览器窗口句柄")
            return
        # 浏览器刚启动时窗口还没初始化完，此时 reparent 容易把 Chromium 的界面线程挂住，
        # 先等它稳定并确认能正常响应，再嵌入。
        self._sleep(1.0)
        if _win32_is_hung(hwnd):
            self._sleep(1.5)
        if _win32_is_hung(hwnd):
            self.log_cb("浏览器窗口暂时无响应，已改为独立窗口显示（不会卡住工具界面）。")
            self.extra_cb("embed_failed", "浏览器窗口未响应")
            return
        # SetParent 也是同步跨进程调用：放到子线程里执行并限时等待，
        # 万一浏览器窗口在嵌入瞬间卡住，也只放弃嵌入，不会拖住整个工具。
        result = {}

        def _do_embed():
            result["ok"] = _win32_embed_window(hwnd, self.embed_parent_hwnd)

        t = threading.Thread(target=_do_embed, daemon=True)
        t.start()
        t.join(6.0)
        if t.is_alive():
            _win32_async(_win32_detach_window, hwnd)
            self.log_cb("嵌入浏览器时窗口无响应，已改为独立窗口显示（不会卡住工具界面）。")
            self.extra_cb("embed_failed", "SetParent 超时")
            return
        if result.get("ok"):
            self.embedded_hwnd = hwnd
            self.log_cb("浏览器已嵌入工具窗口内显示。")
            self.extra_cb("embedded", hwnd)
            # 部分情况下 Chromium 会在 reparent 后重置尺寸，这里再校正两次
            for _ in range(2):
                try:
                    self._sleep(0.35)
                    _win32_async(_win32_fit_child, hwnd, self.embed_parent_hwnd)
                except Exception:
                    break
            threading.Thread(target=self._watch_embedded, args=(hwnd,), daemon=True).start()
        else:
            self.log_cb("嵌入浏览器失败，已改为独立窗口显示（已取消全屏，不会再挡住工具窗口）。")
            self.extra_cb("embed_failed", "SetParent 失败")

    def _watch_embedded(self, hwnd):
        """盯着内嵌的浏览器窗口：尺寸不对就重新铺满，长时间无响应就还原成独立窗口。"""
        hung_since = None
        while not self.stop_event.is_set():
            time.sleep(1.5)
            if self.embedded_hwnd != hwnd:
                return
            if _win32_is_hung(hwnd):
                hung_since = hung_since or time.time()
                if time.time() - hung_since >= 8:
                    self.embedded_hwnd = None
                    _win32_detach_window(hwnd)
                    self.log_cb("内嵌的浏览器窗口长时间无响应，已自动切换为独立窗口显示，请直接在独立浏览器窗口中操作。")
                    self.extra_cb("embed_lost", "浏览器窗口无响应")
                    return
            else:
                hung_since = None
                # 有些电脑上 Chromium 会在嵌入后自己改回原始尺寸，导致只显示左上角一部分，这里定时自愈
                _win32_async(_win32_ensure_fit, hwnd, self.embed_parent_hwnd)

    def _active_page(self, current):
        try:
            open_pages = list(self.browser.pages) if self.browser else []
        except Exception:
            open_pages = []
        if not open_pages:
            raise RuntimeError("浏览器窗口已被关闭。")
        return open_pages[-1]

    def _login(self, page):
        self.status_cb("正在打开学校教学评价登录页…")
        self.log_cb("正在访问 https://jxpj.v.zzu.edu.cn/ …")
        page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
        deadline = time.time() + 600
        filled = False
        notified_captcha = False
        last_err_log = 0
        last_cap_src = ""
        while time.time() < deadline:
            if self.stop_event.is_set():
                return False
            page = self._active_page(page)
            url = page.url
            if ("jxpj.v.zzu.edu.cn" in url and "cas.s.zzu.edu.cn" not in url and "DealSSO" not in url
                    and ("index.html" in url or "#/" in url)):
                self.extra_cb("captcha_clear", None)
                self.status_cb("登录成功")
                self.log_cb(f"已进入教学评价系统：{url}")
                self._sleep(4)
                return True
            try:
                u = page.locator('input[placeholder="请输入学号/工号"]:visible').first
                pw = page.locator('input[placeholder="请输入统一身份认证密码"]:visible').first
                cap_info = page.evaluate(JS_DETECT_CAPTCHA)

                # 换一张验证码
                if self.captcha_refresh_flag:
                    self.captcha_refresh_flag = False
                    if cap_info.get("found"):
                        try:
                            page.locator('.captcha-dialog-wrapper button').filter(has_text="换一张").first.click(timeout=2000)
                        except Exception:
                            try:
                                page.locator('img[src*="captcha"]:visible').first.click(timeout=2000)
                            except Exception:
                                pass
                        last_cap_src = ""
                        self._sleep(1)

                if cap_info.get("found"):
                    if not notified_captcha:
                        tip = cap_info.get('tip') or '验证码'
                        if cap_info.get("hasSendBtn") and cap_info.get("isPhone"):
                            self.log_cb(f"检测到安全验证（{tip}）：需要手机短信验证。请点击工具上的【获取验证码(短信)】（或直接在浏览器里点“获取验证码”），收到短信后在验证码框输入并回车。")
                        elif cap_info.get("hasSendBtn") and not cap_info.get("hasInput"):
                            self.log_cb(f"检测到安全验证（{tip}）：需要手机短信验证，请点击工具上的【获取验证码】（或直接在浏览器里点“获取验证码”），收到短信后在验证码框输入并回车。")
                        else:
                            self.log_cb(f"检测到安全验证（{tip}），已同步显示到工具界面。请在工具验证码框中输入后按回车（或点【提交验证码并登录】），也可以直接在浏览器里输入。")
                        self.extra_cb("captcha_needed", tip)
                        notified_captcha = True
                    # 处理【获取验证码】请求
                    if self.send_code_flag:
                        self.send_code_flag = False
                        if cap_info.get("hasSendBtn"):
                            try:
                                page.locator('[data-zzu-cap-btn="send"]').first.click(timeout=3000)
                                self._sleep(1.8)
                                errs = []
                                try:
                                    errs = page.evaluate("""() => {
                                        const out = [];
                                        document.querySelectorAll('.el-dialog__wrapper .error-text, .el-dialog__wrapper .el-message, .el-message').forEach(el => {
                                            const s = getComputedStyle(el);
                                            const r = el.getBoundingClientRect();
                                            if (s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0) out.push((el.innerText || '').trim());
                                        });
                                        return out;
                                    }""")
                                except Exception:
                                    errs = []
                                errs = [e for e in errs if e]
                                if errs:
                                    self.log_cb("点击“获取验证码”后平台提示：" + " / ".join(errs))
                                else:
                                    self.log_cb("已点击“获取验证码”，短信验证码会发到绑定手机（可能有几十秒延迟），收到后在工具验证码框输入并回车。")
                            except Exception as e:
                                self.log_cb(f"点击“获取验证码”失败（{e}），请在浏览器弹窗里手动点击。")
                        else:
                            self.log_cb("当前页面没有找到可点击的“获取验证码”按钮，请直接在浏览器里操作。")
                    # 把验证码图片同步到工具界面（src 变化时才更新）
                    cur_src = cap_info.get("imgSrc") or ""
                    if cur_src and cur_src != last_cap_src:
                        try:
                            img_loc = page.locator('[data-zzu-cap-input="1"]').first
                            img_el = None
                            # 优先在弹窗或邻近容器里找图片
                            for sel in ('.captcha-dialog-wrapper:visible img', 'img[src*="captcha"]:visible'):
                                cand = page.locator(sel).first
                                if cand.count() and cand.is_visible():
                                    img_el = cand
                                    break
                            if img_el is not None:
                                png = img_el.screenshot(timeout=2000)
                                self.extra_cb("captcha_img", png)
                                last_cap_src = cur_src
                        except Exception:
                            pass

                    # 取出用户在工具中输入并提交的验证码
                    code_to_use = None
                    with self.cap_lock:
                        if self.pending_captcha:
                            code_to_use = self.pending_captcha
                            self.pending_captcha = None
                    if code_to_use:
                        if not cap_info.get("hasInput"):
                            # 手机验证弹窗先要发送短信/出现输入框，验证码暂存
                            with self.cap_lock:
                                self.pending_captcha = code_to_use
                            self.log_cb("安全验证弹窗暂未出现验证码输入框：请先点【获取验证码】发送短信，输入框出现后再提交验证码。")
                        else:
                            inp = page.locator('[data-zzu-cap-input="1"]').first
                            try:
                                inp.click(timeout=2000)
                                inp.fill(code_to_use)
                                self._sleep(0.2)
                                if inp.input_value().strip() != code_to_use.strip():
                                    inp.evaluate("(el, v) => { const s = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set; s.call(el, v); el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); }", code_to_use)
                                clicked_sub = False
                                if cap_info.get("hasOkBtn"):
                                    try:
                                        page.locator('[data-zzu-cap-btn="ok"]').first.click(timeout=3000)
                                        clicked_sub = True
                                    except Exception:
                                        clicked_sub = False
                                if not clicked_sub and cap_info["kind"] == "dialog":
                                    dlg_btns = page.locator('.captcha-dialog-wrap .captcha-btn button')
                                    for bi in range(dlg_btns.count()):
                                        b = dlg_btns.nth(bi)
                                        if (b.inner_text() or "").replace(" ", "") in ("提交", "确定", "验证"):
                                            b.click(timeout=3000)
                                            clicked_sub = True
                                            break
                                if not clicked_sub:
                                    page.locator('button.login-btn:visible').first.click(timeout=3000)
                                self.log_cb("已填入验证码并点击提交，等待平台验证…")
                                last_cap_src = ""
                                notified_captcha = False  # 若验证码错误弹出新提示，允许再次提示并同步新图
                                self._sleep(2.5)
                            except Exception as e:
                                self.log_cb(f"自动填入验证码未成功（{e}），请直接在浏览器弹窗中输入验证码并点击提交。")

                # 普通登录流程（无验证码时自动点击一次登录）
                if u.count() and pw.count() and "cas.s.zzu.edu.cn" in url:
                    err_text = ""
                    if filled:
                        try:
                            body_txt = page.inner_text("body")
                            for kw in ("账号或密码错误", "用户名或密码错误", "账号或密码不正确", "密码错误",
                                       "账号被锁定", "用户不存在", "账号不存在", "验证码错误", "验证码不正确"):
                                if kw in body_txt:
                                    err_text = kw
                                    break
                        except Exception:
                            pass
                    if err_text:
                        if "验证码" in err_text:
                            # 验证码错误：允许重新输入，不终止
                            if time.time() - last_err_log > 8:
                                self.log_cb(f"登录提示：{err_text}，请重新输入验证码（图形验证码点【换一张】可刷新，短信验证码点【获取验证码(短信)】重发）。")
                                last_err_log = time.time()
                        else:
                            # 账号或密码错误/账号异常：明确提示后立即终止，不再反复尝试登录
                            msg = (f"登录失败：{err_text}。已停止自动登录，不会重复尝试（避免触发验证码或锁定账号）。"
                                   f"请核对学号与密码（注意大小写、全半角）后重新运行。")
                            self.log_cb(msg)
                            self.alert_title = "登录失败"
                            raise LoginAbort(msg)
                    if not filled and not cap_info.get("found"):
                        u.fill(self.username)
                        pw.fill(self.password)
                        btn = page.locator('button.login-btn:visible').first
                        self.log_cb("已填入账号密码并点击登录…")
                        btn.click()
                        filled = True
                    elif not filled and cap_info.get("found"):
                        # 出现验证码时也先填好账号密码，确保弹窗提交时有凭据
                        u.fill(self.username)
                        pw.fill(self.password)
                        filled = True
                    elif cap_info.get("found"):
                        # 若密码框被清空（例如重新登录），补填密码但保留用户已输入内容逻辑交给弹窗
                        try:
                            if not pw.input_value().strip():
                                pw.fill(self.password)
                        except Exception:
                            pass
            except LoginAbort:
                raise
            except Exception:
                pass
            self._sleep(1.2)
        raise RuntimeError("等待登录超时（10 分钟）。请确认账号密码正确后重试。")

    def _is_loading(self, page):
        try:
            return bool(page.evaluate("() => !!document.querySelector('.ant-spin-spinning')"))
        except Exception:
            return False

    def _goto_task_list(self, page):
        page = self._active_page(page)
        target_hash = TASK_HASH
        if target_hash in page.url:
            page.reload(wait_until="domcontentloaded")
        else:
            page.evaluate(f"window.location.hash = '{target_hash}'")
        # 等待路由切换完成且列表加载结束
        self._sleep(1.8)
        deadline = time.time() + 12
        while time.time() < deadline and not self.stop_event.is_set():
            try:
                if TASK_HASH in page.url and not self._is_loading(page):
                    break
            except Exception:
                pass
            self._sleep(0.5)
        self._sleep(1.0)
        # 尝试点击“全部”分类（如果页面存在类型筛选）
        try:
            page.evaluate(JS_CLICK_ALL_TAB)
            self._sleep(1.5)
        except Exception:
            pass

    def _list_all_done(self, page):
        """判断待评价列表是否已无可评任务。返回 (是否应终止, 原因)。"""
        try:
            st = page.evaluate(JS_LIST_DONE_STATE)
        except Exception:
            return False, ""
        if st.get("clickable", 0) > 0:
            return False, ""
        if st.get("empty"):
            return True, "列表显示“暂无数据/暂无待评价”"
        if st.get("allProgDone"):
            prog = st.get("progs") or []
            detail = f"（{'、'.join('已完成 %d/%d' % (a, b) for a, b in prog[:3])}）" if prog else ""
            return True, f"列表显示已完成{detail}"
        return False, ""

    def _load_all_tasks(self, page):
        """等待任务列表稳定加载后再返回所有可点的“评价”按钮。"""
        deadline = time.time() + 20
        stable = 0
        items = []
        while time.time() < deadline and not self.stop_event.is_set():
            try:
                page.evaluate(JS_SCROLL_LIST)
            except Exception:
                pass
            loading = self._is_loading(page)
            self._sleep(0.6)
            try:
                items = page.evaluate(JS_TAG_EVAL_BUTTONS, list(EVAL_BTN_TEXTS))
            except Exception:
                items = []
            if loading:
                stable = 0
                continue
            if items:
                stable += 1
                if stable >= 2:      # 连续两次确认有按钮，说明渲染稳定
                    return items
            else:
                stable += 1
                if stable >= 4:      # 空列表需连续确认（避免刚进页面还没渲染就误判完成）
                    return items
        return items

    def _shot(self, page, name):
        """保存关键步骤截图，便于出问题时排查。"""
        try:
            d = os.path.join(os.getcwd(), "zzu_eval_debug")
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, f"{name}_{time.strftime('%H%M%S')}.png")
            page.screenshot(path=p)
            return p
        except Exception:
            return None

    def _fill_questionnaire(self, page):
        page = self._active_page(page)
        # 关闭可能遮挡操作的纯提示弹窗（如“我知道了”）
        try:
            dismissed = page.evaluate(JS_DISMISS_INFO_MODALS)
            if dismissed:
                self.log_cb(f"已关闭提示弹窗：{dismissed}")
                self._sleep(0.8)
        except Exception:
            pass
        self._shot(page, "questionnaire_before")
        # 1. 单选题
        rinfo = page.evaluate(JS_TAG_RADIO_TARGETS, self.option_text)
        n_clicked = page.evaluate(JS_CLICK_TAGGED_RADIOS)
        self._sleep(0.5)
        unchecked = page.evaluate(JS_UNCHECKED_GROUPS)
        if unchecked > 0:
            # 对 JS click 未生效的组用 Playwright 真实鼠标点击补一次
            loc = page.locator('[data-zzu-radio="1"]')
            for i in range(min(loc.count(), 100)):
                try:
                    lbl = loc.nth(i)
                    # 只点击其所在组仍未选中的
                    g_checked = lbl.evaluate("""el => {
                        const g = el.closest('.ant-radio-group');
                        return g ? (!!g.querySelector('label.ant-radio-wrapper-checked') || !!g.querySelector('input[type=radio]:checked')) : el.classList.contains('ant-radio-wrapper-checked');
                    }""")
                    if not g_checked:
                        lbl.scroll_into_view_if_needed(timeout=2000)
                        lbl.click(timeout=2000)
                except Exception:
                    pass
        unchecked_after = page.evaluate(JS_UNCHECKED_GROUPS)
        self.log_cb(f"单选题：识别到 {rinfo['totalGroups']} 组单选，目标选项“{self.option_text}”已匹配 {n_clicked} 组" +
                    (f"，仍有 {unchecked_after} 组未选中（可能是矩阵题或不包含该选项，请留意）。" if unchecked_after else "，全部选中。"))

        # 2. 建议文本框
        ta_items = page.evaluate(JS_TAG_TEXTAREAS)
        filled_count = 0
        # 先填建议类文本框，再补齐其它仍为空的文本框
        for kind_pass in ("suggestion", "other"):
            loc = page.locator(f'textarea[data-zzu-ta="{kind_pass}"]')
            for i in range(loc.count()):
                try:
                    el = loc.nth(i)
                    val = el.input_value()
                    if kind_pass == "other" and val.strip():
                        continue  # 已有内容的非建议框不覆盖
                    el.fill(self.comment)
                    # 校验 React 受控值
                    if not el.input_value().strip():
                        el.evaluate("(ta, txt) => { const s = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set; s.call(ta, txt); ta.dispatchEvent(new Event('input', {bubbles:true})); ta.dispatchEvent(new Event('change', {bubbles:true})); }", self.comment)
                    filled_count += 1
                except Exception:
                    pass
        self.log_cb(f"意见建议：已填写 {filled_count} 个文本框（内容长度 {len(self.comment)} 字）。")
        self._shot(page, "questionnaire_after")
        return page

    def _click_footer_button(self, page, regex_src):
        """按正则匹配页面底部按钮（支持 button / a / 可点击 span），点击并返回文字。"""
        try:
            items = page.evaluate(JS_TAG_FOOTER_BUTTONS, regex_src)
        except Exception:
            items = []
        for it in items:
            loc = page.locator(f'[data-zzu-footer="{it["idx"]}"]').first
            try:
                loc.scroll_into_view_if_needed(timeout=2000)
                loc.click(timeout=4000)
                return it["text"]
            except Exception:
                try:
                    loc.evaluate("el => el.click()")
                    return it["text"]
                except Exception:
                    continue
        return None

    def _handle_modals_loop(self, page, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return
            try:
                res = page.evaluate(JS_HANDLE_MODALS, {"comment": self.comment})
                if res:
                    self.log_cb(f"处理弹窗：点击了“{res['clicked']}”（{res['text']}）")
                    self._sleep(1.5)
                else:
                    self._sleep(0.8)
            except Exception:
                self._sleep(1)

    def _safe_qstate(self, page):
        try:
            return page.evaluate(JS_QUESTIONNAIRE_STATE)
        except Exception:
            return {}

    def _wait_toast_cleared(self, page, seconds=6):
        """等旧的校验提示 toast 消失，避免下一次提交误判为仍然被拦截。"""
        end = time.time() + seconds
        while time.time() < end and not self.stop_event.is_set():
            try:
                msgs = page.evaluate(JS_COLLECT_MESSAGES)
            except Exception:
                return
            if not any(any(k in m for k in ("相同选项", "满分", "认真作答", "不允许", "禁止")) for m in msgs):
                return
            self._sleep(0.4)

    def _wait_submit_outcome(self, page, seconds=8):
        """提交后等待平台响应：自动点弹窗，并监听成功/警告提示。返回 (success, warning, jumped_next)。"""
        end = time.time() + seconds
        success = False
        warning = ""
        jumped_next = False
        while time.time() < end and not self.stop_event.is_set():
            try:
                msgs = page.evaluate(JS_COLLECT_MESSAGES)
            except Exception:
                msgs = []
            for m in msgs:
                if "提交成功" in m or "评价成功" in m:
                    success = True
                if any(k in m for k in ("相同选项", "满分", "认真作答", "不允许", "禁止", "失败")):
                    warning = m
            try:
                res = page.evaluate(JS_HANDLE_MODALS, {"comment": self.comment})
                if res:
                    self.log_cb(f"处理弹窗：点击了“{res['clicked']}”（{res['text']}）")
                    if "提交成功" in (res.get("text") or ""):
                        success = True
                    if res.get("isNext"):
                        jumped_next = True
                        success = True
                        self._sleep(1.5)
                        break
                    self._sleep(1.2)
                    continue
            except Exception:
                pass
            try:
                st = page.evaluate(JS_QUESTIONNAIRE_STATE)
                if st.get("successToast") or st.get("savedText"):
                    success = True
                    break
                if st.get("warning"):
                    warning = st["warning"]
                    break
            except Exception:
                pass
            if success or warning:
                break
            self._sleep(0.45)
        return success, warning, jumped_next

    def _downgrade_answer(self, page, index_from_end):
        """把倒数第 index_from_end+1 个已选目标选项的单选题改选次优选项（如“同意”）。"""
        try:
            return page.evaluate(JS_DOWNGRADE_ONE_GROUP, {"targetText": self.option_text, "indexFromEnd": index_from_end})
        except Exception:
            return None

    def _auto_submit_questionnaire(self, page):
        """自动提交问卷；若被平台“相同选项/满分”校验拦截，自动微调最少题目后重试。返回 (ok, page)。"""
        fixed = 0
        max_fix = 6
        for attempt in range(max_fix + 1):
            page = self._active_page(page)
            # 问卷内分页：“下一页”/“下一位”
            clicked_page = self._click_footer_button(page, r"^(下一页|下一位)")
            if clicked_page:
                self.log_cb(f"问卷内分页：点击“{clicked_page}”，继续填写下一部分…")
                self._sleep(2)
                self._fill_questionnaire(page)
            submit_txt = self._click_footer_button(page, r"^(提交|提交问卷|提交评价|修改并提交)$")
            if not submit_txt:
                st = self._safe_qstate(page)
                if st.get("successToast") or st.get("savedText"):
                    self.log_cb("问卷已处于提交成功状态。")
                    return True, page, False
                self.log_cb("未找到可点击的“提交”按钮（可能已提交过或按钮被禁用）。")
                return False, page, False
            self.log_cb(f"已点击“{submit_txt}”按钮，处理确认弹窗并等待平台响应…")
            success, warning, jumped_next = self._wait_submit_outcome(page, seconds=9)
            page = self._active_page(page)
            if success:
                if jumped_next:
                    self.log_cb("问卷提交成功，已通过“下一门课程”直接进入下一份。")
                else:
                    self.log_cb("问卷提交成功！")
                return True, page, jumped_next
            if warning:
                self.log_cb(f"平台校验提示：{warning}")
                if any(k in warning for k in ("相同选项", "满分", "认真作答", "不允许")):
                    if fixed >= max_fix:
                        self.log_cb("已多次调整答案仍被平台校验拦截，跳过本份，请手动处理。")
                        return False, page, False
                    ch = self._downgrade_answer(page, fixed)
                    if not ch:
                        self.log_cb("未能自动调整单选题（未找到“同意”等次优选项），跳过本份。")
                        return False, page, False
                    fixed += 1
                    self.log_cb(f"为通过平台校验，已把第 {ch['groupIndex']} 题改为“{ch['newText']}”（其余题目保持“{self.option_text}”），重新提交…")
                    self._wait_toast_cleared(page, 6)
                    self._sleep(0.5)
                    continue
                return False, page, False
            # 无明确提示：再等几秒或看页面状态
            self._sleep(2)
            st = self._safe_qstate(page)
            if st.get("successToast") or st.get("savedText"):
                self.log_cb("问卷提交成功！")
                return True, page, False
            if not st.get("hasEnabledSubmit", True):
                self.log_cb("提交按钮已消失/禁用，按已提交处理。")
                return True, page, False
            self.log_cb("未检测到提交成功提示，稍后回列表核对。")
            return False, page, False
        return False, page, False

    def _wait_manual_submit(self, page):
        """仅填写模式：等待用户手动提交，自动感知页面切换/提交成功并继续下一份。"""
        self.resume_event.clear()
        paused_url = page.url
        submitted_seen = 0
        last_warn_log = 0
        while not self.stop_event.is_set():
            if self.resume_event.is_set():
                self.resume_event.clear()
                self.log_cb("收到【继续下一份】指令，继续处理…")
                break
            self._sleep(0.6)
            try:
                cur = self._active_page(page)
                cur_url = cur.url
            except Exception:
                break
            if "middle-page" in cur_url:
                self.log_cb("检测到正在跳转到下一份问卷，自动继续…")
                break
            if cur_url != paused_url:
                self.log_cb("检测到页面已切换（你已提交并进入下一份/返回列表），自动继续处理…")
                break
            st = self._safe_qstate(cur)
            warn = st.get("warning") or ""
            if warn and any(k in warn for k in ("相同选项", "满分", "认真作答", "不允许")):
                if time.time() - last_warn_log > 6:
                    last_warn_log = time.time()
                    self.log_cb(f"平台提示：{warn}")
                    self.log_cb("你的手动提交被平台校验拦截：可把其中 1 题改为“同意”后再提交；或者下次勾选“自动提交问卷”让工具自动微调。")
            if st.get("successToast") or st.get("savedText"):
                submitted_seen += 1
                if submitted_seen >= 2:
                    self.log_cb("检测到本份问卷已提交成功，自动进入下一份…")
                    clicked = self._click_footer_button(cur, r"^下一课程$")
                    if clicked:
                        self.log_cb("已点击“下一课程”按钮，等待跳转…")
                        self._sleep(2.5)
                    break
            else:
                submitted_seen = 0
        return self._active_page(page)

    def run(self):
        try:
            import websocket  # noqa: F401
            from cdp_driver import CDPBrowser  # noqa: F401
        except ImportError:
            self.done_cb(False, "缺少 websocket-client 依赖，请先运行 pip install websocket-client，或使用启动脚本自动安装。")
            return
        page = None
        try:
            page = self._launch_browser()
            if not self._login(page):
                self.close_browser()
                self.done_cb(False, "已停止。")
                return

            attempts = {}       # 任务签名 -> 尝试次数
            completed_count = 0
            last_task_sig = None

            while not self.stop_event.is_set():
                page = self._active_page(page)
                # 平台“下一课程”跳转会先经过 #/middle-page/<编码路径> 中间页并立即 replace 到下一份问卷
                if "middle-page" in page.url:
                    self.status_cb("正在跳转到下一份问卷…")
                    self.log_cb("检测到平台跳转中间页，等待进入下一份问卷…")
                    for _ in range(24):
                        self._sleep(0.5)
                        page = self._active_page(page)
                        if "middle-page" not in page.url:
                            break
                    self._sleep(1.5)
                    continue
                self.status_cb("正在检查待评价任务…")
                url = page.url
                qinfo = page.evaluate(JS_COUNT_QUESTIONNAIRE)

                def _looks_questionnaire(q):
                    return (
                        q.get("radios", 0) > 0
                        or q.get("nativeRadios", 0) > 0
                        or (q.get("textareas", 0) > 0 and (bool(q.get("submitBtns")) or q.get("hasSubmitArea", False)))
                    )

                is_questionnaire = _looks_questionnaire(qinfo)

                # 点击“评价”后会先进入中间路由（如 /my-task/answer/zkd/...）再渲染问卷，
                # 这里给足渲染等待时间，避免还没渲染完就被误判并退回列表
                if not is_questionnaire and ("/answer" in url or "/my-task/answer" in url or self._is_loading(page)):
                    self.log_cb("问卷页面加载中，等待渲染完成…")
                    wait_deadline = time.time() + 20
                    while time.time() < wait_deadline and not self.stop_event.is_set():
                        self._sleep(1.0)
                        page = self._active_page(page)
                        try:
                            qinfo = page.evaluate(JS_COUNT_QUESTIONNAIRE)
                        except Exception:
                            qinfo = {}
                        if _looks_questionnaire(qinfo):
                            is_questionnaire = True
                            break

                # 如果不在问卷页，也不在任务列表/任务详情相关地址，则进入我的任务
                if not is_questionnaire and (("index.html" not in url) or ("/answer" not in url and "/my-task" not in url)):
                    self.log_cb("进入“我的任务-待评价”列表…")
                    self._goto_task_list(page)
                    page = self._active_page(page)
                    qinfo = page.evaluate(JS_COUNT_QUESTIONNAIRE)
                    is_questionnaire = _looks_questionnaire(qinfo)

                if is_questionnaire:
                    self.status_cb("正在填写当前问卷…")
                    self.log_cb(f"开始填写问卷页面：{page.url}")
                    self._sleep(1.5)
                    page = self._fill_questionnaire(page)
                    qinfo = page.evaluate(JS_COUNT_QUESTIONNAIRE)

                    if not self.auto_submit:
                        self.status_cb("已填写完成，等待你手动核对并点击提交")
                        self.log_cb("【仅填写模式】问卷已填好！请在浏览器中检查并手动点击“提交”。提交后工具会自动检测页面变化并继续下一份，无需手动点按钮；也可随时点击【继续下一份】立即继续。")
                        page = self._wait_manual_submit(page)
                        if self.stop_event.is_set():
                            break
                        continue

                    ok, page, jumped_next = self._auto_submit_questionnaire(page)
                    self._shot(page, "after_submit")
                    if ok:
                        completed_count += 1
                        if jumped_next:
                            self.log_cb(f"已通过“下一门课程”进入下一份问卷（累计提交 {completed_count} 份），无需返回列表。")
                            self._sleep(2.5)
                            continue
                        self.log_cb("本份问卷已提交成功，返回待评价列表继续检查…")
                    else:
                        self.log_cb("本份问卷未能确认提交成功，返回待评价列表继续检查…")
                    self._goto_task_list(self._active_page(page))
                    continue

                # 非问卷页：列表或任务详情页，寻找“评价”按钮
                items = self._load_all_tasks(page)
                if not items:
                    # 若只是暂时加载慢或进入了未知页面，先尝试回一次任务列表
                    if "/my-task/main" not in page.url:
                        self.log_cb("当前页面暂无问卷题目，正在跳转回“我的任务-待评价”列表…")
                        self._goto_task_list(page)
                        items = self._load_all_tasks(page)
                if items:
                    self.log_cb(f"在待评价列表中找到 {len(items)} 个可点击的“评价”入口。")
                else:
                    # 终止判断：没有可点的“评价”入口，且页面显示“已完成/暂无待评价”时，直接结束程序
                    done_all, reason = self._list_all_done(page)
                    if done_all:
                        self.log_cb(f"检测到{reason}，当前没有待评价任务，程序自动终止。")
                        self._shot(page, "all_done")
                        break

                candidates = []
                for it in items:
                    sig = f"{page.url}|{it['info']}|{it['idx']}"
                    # 用不带 idx 的信息做稳定性签名（idx 可能随列表顺序变化，idx 仅作同轮去重）
                    stable_sig = it["info"]
                    cnt = attempts.get(stable_sig, 0)
                    if cnt < 2:
                        candidates.append((it, stable_sig, cnt))

                if not candidates:
                    if items and len(attempts) > 0:
                        self.log_cb(f"剩余 {len(items)} 个评价入口均多次尝试未能提交成功，跳过并结束。")
                        self.log_cb("如有跳过的项目，可能是特殊题型或页面限制，请查看 zzu_eval_debug 目录里的截图，或在浏览器中手动查看。")
                    else:
                        # 区分“确实全部评完”还是“评价按钮是灰色的（需先选评价等级）”
                        blocked = 0
                        try:
                            blocked = page.evaluate(JS_COUNT_BLOCKED_EVAL)
                        except Exception:
                            blocked = 0
                        if blocked:
                            self.log_cb(f"发现 {blocked} 个灰色的“评价”按钮（不可点击），通常是平台要求先完成“评价等级选择”。")
                            self.log_cb("请在浏览器窗口中先为课程选好评价等级，再重新点击【开始自动评价】。")
                        else:
                            self.log_cb("待评价列表中未发现更多可评价的“评价”入口，全部任务已处理完毕！")
                        self._shot(page, "list_empty")
                    break

                # 选择尝试次数最少的候选，避免同一项反复卡死
                candidates.sort(key=lambda x: x[2])
                target_it, sig, _ = candidates[0]
                attempts[sig] = attempts.get(sig, 0) + 1

                self.log_cb(f"进入评价：{target_it['info'][:70] or target_it['text']}（第 {attempts[sig]} 次尝试）")
                self.status_cb(f"正在处理：{target_it['info'][:30]}")
                before_url = page.url
                try:
                    btn_loc = page.locator(f'[data-zzu-btn-idx="{target_it["idx"]}"]')
                    btn_loc.scroll_into_view_if_needed(timeout=3000)
                    btn_loc.click(timeout=5000)
                except Exception:
                    # JS 兜底点击
                    page.evaluate("""idx => {
                        const el = document.querySelector(`[data-zzu-btn-idx="${idx}"]`);
                        if (el) el.click();
                    }""", target_it["idx"])
                # 等待跳转到答题路由或问卷渲染出来（最长 20 秒）
                for _ in range(40):
                    self._sleep(0.5)
                    try:
                        cur = self._active_page(page)
                        cur_info = cur.evaluate(JS_COUNT_QUESTIONNAIRE)
                        cur_url = cur.url
                        on_answer_route = ("/answer" in cur_url or "/my-task/answer" in cur_url)
                        if cur_info["radios"] > 0 or cur_info["nativeRadios"] > 0 or (cur_url != before_url and on_answer_route):
                            break
                    except Exception:
                        pass
                self._sleep(2.5)

            if not self.stop_event.is_set():
                self.status_cb(f"处理完成，共提交 {completed_count} 份问卷")
                self.log_cb(f"===== 运行结束：本次共提交 {completed_count} 份问卷 =====")
                self.log_cb("浏览器窗口将保留供你查看核对，关闭本工具窗口时会自动关闭浏览器。")
                self.done_cb(True, f"完成！本次共提交 {completed_count} 份问卷。")
            else:
                self.done_cb(False, "已手动停止。浏览器窗口保持打开供你核对。")
        except LoginAbort as e:
            self.log_cb(str(e))
            self.done_cb(False, str(e))
        except Exception as e:
            self.log_cb(f"发生异常：{e}")
            try:
                if page and not page.is_closed():
                    p = self._shot(page, "error")
                    if p:
                        self.log_cb(f"已保存当前页面截图到 {p} 便于排查。")
            except Exception:
                pass
            self.done_cb(False, f"出错中断：{e}")


class EvalApp:
    def __init__(self, root):
        self.root = root
        self.root.title("郑州大学教学评价自动填写工具")
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        # 进程已按物理像素工作：窗口尺寸按 DPI 等比放大，保证在 125%/150% 缩放的电脑上观感一致
        s = _dpi_scale()
        logical_sw = sw / s
        logical_sh = sh / s
        win_w = int(max(940, min(1500, logical_sw - 100)) * s)
        win_h = int(max(560, min(1010, logical_sh - 70)) * s)
        self.root.geometry(f"{win_w}x{win_h}")
        self.root.minsize(int(900 * s), int(540 * s))
        self.worker = None
        self.msg_queue = queue.Queue()
        self._captcha_photo = None
        self.browser_hwnd = None
        self._resize_job = None
        self._flash_job = None

        self._build_ui()
        self.root.after(150, self._poll_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    BG = "#f3f6fb"
    CARD = "#ffffff"
    BORDER = "#d8e0ee"
    TEXT = "#1f2937"
    MUTED = "#6b7280"
    ACCENT = "#2563eb"
    ACCENT_DARK = "#1d4ed8"
    SEND_BG = "#eef2f9"
    SEND_FLASH = "#ffeb3b"

    def _init_style(self):
        """用 ttk clam 主题 + 统一配色做现代化扁平风格（零额外依赖，不影响体积）。"""
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        BG, CARD, BORDER, TEXT, MUTED, ACCENT = (
            self.BG, self.CARD, self.BORDER, self.TEXT, self.MUTED, self.ACCENT
        )
        self.root.configure(bg=BG)
        self.root.option_add("*TCombobox*Listbox.font", ("微软雅黑", 10))
        self.root.option_add("*TCombobox*Listbox.background", "#ffffff")
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        style.configure(".", background=BG, foreground=TEXT, font=("微软雅黑", 10))
        style.configure("TFrame", background=BG)
        style.configure("TLabelframe", background=CARD, bordercolor=BORDER, borderwidth=1, relief="solid")
        style.configure("TLabelframe.Label", background=CARD, foreground="#334155", font=("微软雅黑", 10, "bold"))
        style.configure("TLabel", background=CARD, foreground=TEXT)
        style.configure("Note.TLabel", background=BG, foreground=MUTED, font=("微软雅黑", 9))
        style.configure("Status.TLabel", background=BG, foreground=ACCENT, font=("微软雅黑", 10, "bold"))
        style.configure(
            "TEntry", fieldbackground="#ffffff", bordercolor=BORDER, lightcolor=BORDER,
            darkcolor=BORDER, padding=5, insertcolor=TEXT,
        )
        style.map(
            "TEntry",
            bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)], darkcolor=[("focus", ACCENT)],
        )
        style.configure(
            "TCombobox", fieldbackground="#ffffff", background="#eef2f9",
            bordercolor=BORDER, arrowcolor="#475569", padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", "#ffffff")],
            bordercolor=[("focus", ACCENT)],
            selectbackground=[("readonly", "#ffffff")],
            selectforeground=[("readonly", TEXT)],
        )
        style.configure("TCheckbutton", background=CARD, foreground=TEXT)
        style.map("TCheckbutton", background=[("active", CARD)])
        # 自绘复选框：未选中为灰边白底方块，选中为蓝底白勾（clam 默认用 ✗ 表示选中，容易误解）
        self._cb_img_un = tk.PhotoImage(data=CB_UNCHECKED_B64)
        self._cb_img_on = tk.PhotoImage(data=CB_CHECKED_B64)
        style.element_create(
            "Modern.Checkbutton.indicator", "image", self._cb_img_un,
            ("selected", self._cb_img_on), ("disabled", self._cb_img_un),
        )
        style.layout("Modern.TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("Modern.Checkbutton.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                    ("Checkbutton.label", {"sticky": "nswe"}),
                ]}),
            ]}),
        ])
        style.configure("Modern.TCheckbutton", background=CARD, foreground=TEXT, padding=(2, 4))
        style.map(
            "Modern.TCheckbutton",
            background=[("active", CARD)],
            foreground=[("disabled", "#9aa4b2")],
        )
        style.configure(
            "Vertical.TScrollbar", background="#cbd5e1", troughcolor="#eef2f8",
            bordercolor="#eef2f8", arrowcolor="#64748b",
        )
        style.configure(
            "Secondary.TButton", background="#e8eef9", foreground="#24344d",
            font=("微软雅黑", 10), padding=(12, 6), borderwidth=0, focusthickness=0,
        )
        style.map(
            "Secondary.TButton",
            background=[("disabled", "#f1f4fa"), ("pressed", "#c7d7f5"), ("active", "#d7e3f8")],
            foreground=[("disabled", "#a6b0bf")],
        )
        style.configure(
            "Accent.TButton", background=ACCENT, foreground="#ffffff",
            font=("微软雅黑", 9, "bold"), padding=(10, 5), borderwidth=0, focusthickness=0,
        )
        style.map(
            "Accent.TButton",
            background=[("active", self.ACCENT_DARK), ("pressed", "#1e40af"), ("disabled", "#a9c1f2")],
            foreground=[("disabled", "#eef3ff")],
        )
        style.configure(
            "Start.TButton", background="#2563eb", foreground="#ffffff",
            font=("微软雅黑", 15, "bold"), padding=(18, 14), borderwidth=0, focusthickness=0,
        )
        style.map(
            "Start.TButton",
            background=[("disabled", "#9db8ee"), ("pressed", "#1e40af"), ("active", "#1d4ed8")],
            foreground=[("disabled", "#eef4ff")],
        )

    def _build_ui(self):
        self._init_style()
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        # 顶部标题栏（深蓝横幅）
        header = tk.Frame(main, bg="#1e40af", padx=16, pady=10)
        header.pack(fill="x", pady=(0, 10))
        tk.Label(
            header, text="郑州大学教学评价自动填写工具", bg="#1e40af", fg="#ffffff",
            font=("微软雅黑", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            header, text="登录 https://jxpj.v.zzu.edu.cn/ ｜ 单选题默认全选“非常同意” ｜ 意见建议自动填写下方通用评价",
            bg="#1e40af", fg="#c7d7fe", font=("微软雅黑", 9),
        ).pack(anchor="w", pady=(2, 0))

        # 上半部分左右分栏：左侧表单+验证码，右侧运行日志
        top = ttk.Frame(main)
        top.pack(fill="x")
        left = ttk.Frame(top)
        left.pack(side="left", fill="y", anchor="n")
        right = ttk.Frame(top)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

        form = ttk.LabelFrame(left, text=" 账号与评价内容 ", padding=(10, 8))
        form.pack(fill="x")
        self.form = form

        ttk.Label(form, text="学号 / 账户：").grid(row=0, column=0, sticky="w", padx=4, pady=6)
        self.var_user = tk.StringVar()
        ttk.Entry(form, textvariable=self.var_user, width=32).grid(row=0, column=1, sticky="w", padx=4, pady=6)

        ttk.Label(form, text="统一身份认证密码：").grid(row=0, column=2, sticky="w", padx=(18, 4), pady=6)
        self.var_pwd = tk.StringVar()
        self.pwd_entry = ttk.Entry(form, textvariable=self.var_pwd, show="●", width=22)
        self.pwd_entry.grid(row=0, column=3, sticky="w", padx=4, pady=6)
        self.var_pwd.trace_add("write", lambda *a: self._check_pwd_input())

        self.var_show_pwd = tk.BooleanVar(value=False)
        def toggle_pwd():
            self.pwd_entry.config(show="" if self.var_show_pwd.get() else "●")
        ttk.Checkbutton(form, text="显示", variable=self.var_show_pwd, command=toggle_pwd, style="Modern.TCheckbutton").grid(row=0, column=4, padx=4)

        ttk.Label(form, text="默认全部选择该选项：").grid(row=1, column=0, sticky="w", padx=4, pady=6)
        self.var_option = tk.StringVar(value="非常同意")
        self.cmb_option = ttk.Combobox(
            form,
            textvariable=self.var_option,
            width=12,
            state="readonly",
            values=["非常同意", "同意", "一般", "不同意", "非常不同意"],
        )
        self.cmb_option.grid(row=1, column=1, sticky="w", padx=4, pady=6)

        ttk.Label(form, text="“我对本门课程或老师的建议是”内容：").grid(row=2, column=0, sticky="nw", padx=4, pady=6)
        self.txt_comment = tk.Text(
            form, width=52, height=3, font=("微软雅黑", 10),
            bg="#ffffff", fg=self.TEXT, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.ACCENT,
            padx=8, pady=6, insertbackground=self.TEXT,
        )
        self.txt_comment.insert("1.0", DEFAULT_COMMENT)
        self.txt_comment.grid(row=2, column=1, columnspan=4, sticky="w", padx=4, pady=6)

        self.var_auto = tk.BooleanVar(value=True)
        ttk.Checkbutton(form, text="自动提交问卷（取消勾选则只填好，由你在浏览器里手动核对并提交；提交后工具也会自动接着处理下一份）", variable=self.var_auto, style="Modern.TCheckbutton").grid(
            row=3, column=1, columnspan=4, sticky="w", padx=4, pady=(2, 6)
        )
        self.lbl_pwd_hint = ttk.Label(form, text="", foreground="#dc2626")
        self.lbl_pwd_hint.grid(row=5, column=0, columnspan=5, sticky="w", padx=4, pady=(0, 2))

        self.var_embed = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            form,
            text="在工具窗口内显示浏览器（推荐；取消勾选则用独立窗口，且不会全屏遮挡工具）",
            variable=self.var_embed,
            style="Modern.TCheckbutton",
        ).grid(row=6, column=1, columnspan=4, sticky="w", padx=4, pady=(0, 4))

        cap_frame = ttk.LabelFrame(left, text=" 验证码（若登录时出现安全验证/图形验证码，可直接在此处输入） ", padding=(10, 8))
        cap_frame.pack(fill="x", pady=(8, 0))
        self.cap_frame = cap_frame
        cap_frame.columnconfigure(5, weight=1)
        cap_frame.rowconfigure(0, weight=1)
        cap_frame.rowconfigure(1, weight=1)
        ttk.Label(cap_frame, text="验证码：").grid(row=0, column=0, sticky="w", padx=(2, 4))
        self.var_captcha = tk.StringVar()
        self.entry_captcha = ttk.Entry(cap_frame, textvariable=self.var_captcha, width=14, font=("微软雅黑", 11))
        self.entry_captcha.grid(row=0, column=1, sticky="w", padx=4, pady=(2, 0))
        self.entry_captcha.bind("<Return>", lambda e: self._on_submit_captcha())
        ttk.Button(cap_frame, text="提交验证码并登录", command=self._on_submit_captcha, style="Accent.TButton").grid(
            row=0, column=2, padx=6, pady=(2, 0)
        )
        # 用 tk.Button 便于“需要验证码时标黄闪烁”
        self.btn_send_code = tk.Button(
            cap_frame,
            text="获取验证码(短信)",
            command=self._on_send_code,
            bg=self.SEND_BG,
            activebackground=self.SEND_FLASH,
            fg=self.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground="#cbd5e1",
            padx=10,
            pady=4,
            font=("微软雅黑", 9),
            cursor="hand2",
        )
        self.btn_send_code.grid(row=0, column=3, padx=4, pady=(2, 0))
        ttk.Button(cap_frame, text="换一张", command=self._on_refresh_captcha, style="Secondary.TButton").grid(
            row=0, column=4, padx=4, pady=(2, 0)
        )
        self.captcha_img_label = ttk.Label(cap_frame, text="出现图形验证码时会自动同步显示图片", foreground="#94a3b8")
        self.captcha_img_label.grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 2), padx=4)
        # 开始按钮：放在验证码右侧空白处，尽量大且醒目
        self.btn_start = ttk.Button(
            cap_frame, text="▶ 开始自动评价", command=self._on_start, style="Start.TButton", cursor="hand2"
        )
        self.btn_start.grid(row=0, column=5, rowspan=2, sticky="nsew", padx=(14, 2), pady=2)

        btns = ttk.Frame(main)
        btns.pack(fill="x", pady=(8, 6))
        self.btn_stop = ttk.Button(btns, text="■ 停止", command=self._on_stop, state="disabled", style="Secondary.TButton")
        self.btn_stop.pack(side="left", padx=(0, 8))
        self.btn_next = ttk.Button(btns, text="继续下一份", command=self._on_next, state="disabled", style="Secondary.TButton")
        self.btn_next.pack(side="left", padx=(0, 8))
        self.btn_big = ttk.Button(btns, text="放大浏览器区", command=self._toggle_browser_big, style="Secondary.TButton")
        self.btn_big.pack(side="left")
        self.var_status = tk.StringVar(value="就绪")
        ttk.Label(btns, textvariable=self.var_status, style="Status.TLabel").pack(side="left", padx=16)

        log_frame = ttk.LabelFrame(right, text=" 运行日志 ", padding=(8, 6))
        log_frame.pack(fill="both", expand=True)
        self.log_frame = log_frame
        self.txt_log = scrolledtext.ScrolledText(
            log_frame, state="disabled", height=6, font=("Consolas", 10), wrap="word",
            bg="#0f172a", fg="#e2e8f0", insertbackground="#e2e8f0", selectbackground="#334155",
            relief="flat", bd=0, padx=10, pady=8,
        )
        self.txt_log.pack(fill="both", expand=True)

        browser_frame = ttk.LabelFrame(main, text=" 浏览器（内嵌显示，可直接在此操作） ", padding=6)
        browser_frame.pack(fill="both", expand=True, pady=(2, 4))
        self.browser_frame = browser_frame
        self.browser_host = tk.Frame(browser_frame, bg="#e8eef7")
        self.browser_host.pack(fill="both", expand=True)
        self.browser_hint = tk.Label(
            self.browser_host,
            text="点击【▶ 开始自动评价】后，浏览器会显示在这个区域",
            bg="#e8eef7",
            fg="#8a97ab",
            font=("微软雅黑", 11),
        )
        self.browser_hint.place(relx=0.5, rely=0.5, anchor="center")
        self.browser_host.bind("<Configure>", self._on_browser_host_configure)

        note = ttk.Label(
            main,
            text="说明：密码仅用于登录，不写入任何文件；密码只能包含英文字母、数字和半角符号（不支持中文/全角字符/空格）。运行日志仅显示在窗口中，不写入文件。",
            style="Note.TLabel",
            wraplength=760,
        )
        note.pack(anchor="w")
        self.note = note
        self._big_browser = False

    def _toggle_browser_big(self):
        """隐藏/恢复账号表单与日志，把空间让给内嵌浏览器（验证码区保留）。"""
        self._big_browser = not self._big_browser
        if self._big_browser:
            self.form.pack_forget()
            self.log_frame.pack_forget()
            self.note.pack_forget()
            self.btn_big.configure(text="恢复布局")
        else:
            self.form.pack(fill="x", before=self.cap_frame)
            self.log_frame.pack(fill="both", expand=True)
            self.note.pack(anchor="w", after=self.browser_frame)
            self.btn_big.configure(text="放大浏览器区")
        self.browser_frame.pack_configure(fill="both", expand=True)

    def _flash_send_code(self, times=3):
        """需要验证码时：把“获取验证码(短信)”按钮标黄并闪烁指定次数。"""
        if getattr(self, "_flash_job", None):
            try:
                self.root.after_cancel(self._flash_job)
            except Exception:
                pass
            self._flash_job = None
        seq = []
        for _ in range(times):
            seq += [self.SEND_FLASH, self.SEND_BG]
        highlight = self.SEND_FLASH
        normal = self.SEND_BG

        def step(i=0):
            if i >= len(seq):
                self.btn_send_code.configure(bg=highlight)  # 结束后保持黄色，提示需要点击
                self._flash_job = None
                return
            self.btn_send_code.configure(bg=seq[i])
            self._flash_job = self.root.after(280, lambda: step(i + 1))

        step()

    def _reset_send_code_btn(self):
        if getattr(self, "_flash_job", None):
            try:
                self.root.after_cancel(self._flash_job)
            except Exception:
                pass
            self._flash_job = None
        try:
            self.btn_send_code.configure(bg=self.SEND_BG)
        except Exception:
            pass

    def _log(self, msg):
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", line + "\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "status":
                    self.var_status.set(payload)
                elif kind == "captcha_img":
                    try:
                        b64 = base64.b64encode(payload).decode("ascii")
                        photo = tk.PhotoImage(data=b64)
                        self._captcha_photo = photo.zoom(2, 2)
                        self.captcha_img_label.configure(image=self._captcha_photo, text="")
                    except Exception:
                        self.captcha_img_label.configure(text="（验证码图片预览加载失败，请查看浏览器弹窗）", image="")
                elif kind == "captcha_clear":
                    self._captcha_photo = None
                    self.captcha_img_label.configure(image="", text="出现图形验证码时会自动同步显示图片")
                    self.var_captcha.set("")
                    self._reset_send_code_btn()
                elif kind == "captcha_needed":
                    self._flash_send_code()
                elif kind == "embedded":
                    self.browser_hwnd = int(payload)
                    try:
                        self.browser_hint.place_forget()
                    except Exception:
                        pass
                    self._do_resize_embedded()
                elif kind == "embed_failed":
                    self._log(f"浏览器未嵌入：{payload}。已改用独立窗口显示（不会全屏遮挡）。")
                elif kind == "embed_lost":
                    self.browser_hwnd = None
                    self._log(f"{payload}，已切换为独立窗口显示。")
                    self.browser_hint.configure(text="浏览器已切换为独立窗口显示，请使用弹出的浏览器窗口")
                    try:
                        self.browser_hint.place(relx=0.5, rely=0.5, anchor="center")
                    except Exception:
                        pass
                elif kind == "done":
                    ok, msg = payload
                    self.btn_start.configure(state="normal")
                    self.btn_stop.configure(state="disabled")
                    self.btn_next.configure(state="disabled")
                    self.var_status.set(msg)
                    if ok:
                        messagebox.showinfo("运行完成", msg)
                    else:
                        self._log(msg)
                        title = getattr(self.worker, "alert_title", None) if self.worker else None
                        if title:
                            messagebox.showwarning(title, msg)
        except queue.Empty:
            pass
        self.root.after(150, self._poll_queue)

    def _on_browser_host_configure(self, event=None):
        if not self.browser_hwnd:
            return
        if self._resize_job:
            try:
                self.root.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.root.after(120, self._do_resize_embedded)

    def _do_resize_embedded(self):
        self._resize_job = None
        if self.browser_hwnd:
            # 跨进程 MoveWindow 是同步调用，浏览器卡住时会阻塞调用线程，必须放到后台线程执行
            _win32_async(_win32_fit_child, self.browser_hwnd, self.browser_host.winfo_id())

    def _invalid_pwd_chars(self, pwd):
        """返回密码中不符合“英文字母、数字和半角符号”的字符列表（去重）。"""
        bad = []
        for ch in pwd:
            if not (0x21 <= ord(ch) <= 0x7E):
                if ch not in bad:
                    bad.append(ch)
        return bad

    def _check_pwd_input(self):
        pwd = self.var_pwd.get()
        bad = self._invalid_pwd_chars(pwd)
        if bad:
            self.lbl_pwd_hint.configure(
                text="密码含不支持的字符：仅限英文字母、数字和半角符号（不能含中文、全角字符或空格）"
            )
        else:
            self.lbl_pwd_hint.configure(text="")

    def _on_start(self):
        user = self.var_user.get().strip()
        pwd = self.var_pwd.get()
        comment = self.txt_comment.get("1.0", "end").strip()
        option = self.var_option.get().strip()
        if option not in ("非常同意", "同意", "一般", "不同意", "非常不同意"):
            option = "非常同意"
        if not user or not pwd:
            messagebox.showwarning("提示", "请输入郑州大学学号和统一身份认证密码。")
            return
        bad = self._invalid_pwd_chars(pwd)
        if bad:
            shown = "、".join("“" + c + "”" if c.strip() else "空格" for c in bad[:6])
            more = " 等" if len(bad) > 6 else ""
            messagebox.showwarning(
                "密码格式有误",
                "密码只能包含英文字母、数字和半角符号，不能包含中文、全角字符或空格。\n\n"
                f"检测到的非法字符：{shown}{more}\n\n"
                "请切换到英文/半角输入法重新输入，可勾选“显示”核对密码。",
            )
            self._log(f"密码校验未通过：包含不支持的字符 {shown}{more}")
            return
        if not comment:
            messagebox.showwarning("提示", "请填写通用评价内容。")
            return

        self._log("=" * 50)
        self._log(f"新一次运行：账号 {user} ｜ 目标选项“{option}” ｜ 自动提交={'是' if self.var_auto.get() else '否'}")
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.btn_next.configure(state="disabled" if self.var_auto.get() else "normal")

        self.var_captcha.set("")
        self.msg_queue.put(("captcha_clear", None))
        self.browser_hwnd = None
        try:
            self.browser_hint.configure(text="点击【▶ 开始自动评价】后，浏览器会显示在这个区域")
            self.browser_hint.place(relx=0.5, rely=0.5, anchor="center")
        except Exception:
            pass
        embed_parent = None
        if self.var_embed.get():
            try:
                embed_parent = int(self.browser_host.winfo_id())
            except Exception:
                embed_parent = None
        self.worker = EvalWorker(
            username=user,
            password=pwd,
            comment=comment,
            option_text=option,
            auto_submit=self.var_auto.get(),
            log_cb=lambda m: self.msg_queue.put(("log", m)),
            status_cb=lambda s: self.msg_queue.put(("status", s)),
            done_cb=lambda ok, m: self.msg_queue.put(("done", (ok, m))),
            extra_cb=lambda kind, payload: self.msg_queue.put((kind, payload)),
            embed_parent_hwnd=embed_parent,
        )
        self.worker.start()

    def _on_submit_captcha(self):
        code = self.var_captcha.get().strip()
        if not code:
            self._log("请先输入验证码，再点击【提交验证码并登录】。")
            return
        if not self.worker or not self.worker.is_alive():
            messagebox.showinfo("提示", "请先点击【开始自动评价】启动浏览器登录。")
            return
        self.worker.submit_captcha(code)
        self.var_captcha.set("")
        self._reset_send_code_btn()
        self._log(f"已提交验证码（{len(code)} 位）给浏览器处理…")
        self.entry_captcha.focus_set()

    def _on_refresh_captcha(self):
        if self.worker and self.worker.is_alive():
            self.worker.refresh_captcha()
        else:
            self._log("请先点击【开始自动评价】启动登录流程。")

    def _on_send_code(self):
        if self.worker and self.worker.is_alive():
            self.worker.send_code()
            self._reset_send_code_btn()
            self._log("已请求点击“获取验证码”，若页面有短信验证弹窗将向绑定手机发送验证码…")
        else:
            self._log("请先点击【开始自动评价】启动登录流程。")

    def _on_stop(self):
        if self.worker:
            self.worker.stop()
            self._log("正在停止任务…")
        self.btn_stop.configure(state="disabled")
        self.btn_next.configure(state="disabled")

    def _on_next(self):
        if self.worker:
            self._log("收到“继续下一份”指令，继续扫描剩余任务…")
            self.worker.resume_manual()

    def _on_close(self):
        worker = self.worker
        if worker:
            try:
                worker.stop()
            except Exception:
                pass
            # 关闭浏览器可能需要等待 CDP 响应，放后台线程并限时等待，避免关窗口时卡住
            t = threading.Thread(target=worker.close_browser, daemon=True)
            t.start()
            t.join(3.0)
        self.root.destroy()


def _selftest():
    """打包自检：验证 Tk 与 Edge/Chrome CDP 在冻结环境里可用，结果写入 TEMP\\zzu_selftest.txt。"""
    out = os.path.join(os.environ.get("TEMP", "."), "zzu_selftest.txt")
    lines = []
    try:
        r = tk.Tk()
        r.withdraw()
        lines.append("tk: ok")
        r.destroy()
    except Exception as e:
        lines.append("tk: FAIL " + repr(e))
    try:
        from cdp_driver import CDPBrowser

        br = CDPBrowser(window_args=["--window-position=0,0", "--window-size=1000,700"]).start()
        page = br.pages[0]
        page.goto("https://example.com/", timeout=30000)
        lines.append("cdp(%s): ok | title=%s" % (br.browser_name.lower(), page.title()))
        br.close()
        lines.append("RESULT=OK")
    except Exception as e:
        lines.append("cdp: FAIL " + repr(e))
        lines.append("RESULT=FAIL")
    try:
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except Exception:
        pass


def _apply_frozen_tcl_paths():
    """冻结环境中显式指定 Tcl/Tk 数据目录，并返回数据是否完整。

    PyInstaller 单文件版会把 _tcl_data/_tk_data 解压到临时目录（%TEMP%\\_MEIxxxx），
    若临时目录权限异常或被杀软拦截，init.tcl 可能缺失，导致 Tcl 抛出
    "Can't find a usable init.tcl" 并直接崩溃。这里提前校验并给出中文提示。
    """
    if not getattr(sys, "frozen", False):
        return True
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return True
    tcl_dir = os.path.join(base, "_tcl_data")
    tk_dir = os.path.join(base, "_tk_data")
    ok = True
    if os.path.isfile(os.path.join(tcl_dir, "init.tcl")):
        os.environ["TCL_LIBRARY"] = tcl_dir
    else:
        ok = False
    if os.path.isfile(os.path.join(tk_dir, "tk.tcl")):
        os.environ["TK_LIBRARY"] = tk_dir
    else:
        ok = False
    return ok


def main():
    # 必须在创建任何窗口前声明 DPI 感知，否则高缩放屏幕上内嵌浏览器无法正确铺满
    _enable_dpi_awareness()
    if "--selftest" in sys.argv:
        _selftest()
        return
    if not _apply_frozen_tcl_paths():
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                0,
                "程序未能正常解压界面库文件（init.tcl / tk.tcl 缺失）。\n\n"
                "常见原因：\n"
                "1. 杀毒软件把解压出的文件拦截或隔离；\n"
                "2. 单文件版解压到的临时目录权限异常；\n"
                "3. 程序文件下载不完整。\n\n"
                "建议：改用「文件夹版」（解压后双击其中的 exe），"
                "或关闭杀毒软件后重新运行单文件版。",
                "启动失败 - 界面库缺失",
                0x10,
            )
        except Exception:
            pass
        return
    root = tk.Tk()
    EvalApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
