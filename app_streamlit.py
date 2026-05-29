#!/usr/bin/env python3
"""MiniMax Studio — Streamlit GUI with async task queue & results gallery."""

import subprocess
import json
import os
import glob
import time
import tempfile
import threading
from datetime import datetime

import streamlit as st

OUT_DIR = os.path.expanduser("~/Desktop/mmx_outputs")
os.makedirs(OUT_DIR, exist_ok=True)

st.set_page_config(page_title="MiniMax Studio", page_icon="🎨", layout="wide")


# ═══════════════════ Session State Init ═══════════════════

def init_state():
    if "tasks" not in st.session_state:
        st.session_state.tasks = []
    if "lock" not in st.session_state:
        st.session_state.lock = threading.Lock()


init_state()


# ═══════════════════ Task Processing ═══════════════════

def _process_task(task):
    """Run a single task (called from thread)."""
    try:
        task["status"] = "processing"
        out, err = run_mmx(task["args"], timeout=task.get("timeout", 120))
        if err:
            task["status"] = "failed"
            task["error"] = err
        else:
            task["status"] = "done"
            task["result"] = out
            # Try to parse output path
            try:
                data = json.loads(out) if isinstance(out, str) else out
                if isinstance(data, dict):
                    task["output_file"] = data.get("saved", "")
                    if isinstance(task["output_file"], list):
                        task["output_files"] = task["output_file"]
                        task["output_file"] = task["output_files"][0] if task["output_files"] else ""
            except:
                pass
    except Exception as e:
        task["status"] = "failed"
        task["error"] = str(e)


def check_tasks():
    """Check for pending tasks and start processing one."""
    with st.session_state.lock:
        for task in st.session_state.tasks:
            if task["status"] == "pending":
                t = threading.Thread(target=_process_task, args=(task,), daemon=True)
                t.start()
                break


# ═══════════════════ Helpers ═══════════════════

def run_mmx(args, timeout=120):
    cmd = ["mmx"] + args + ["--output", "json"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            return None, r.stderr or r.stdout or "Unknown error"
        return r.stdout.strip(), None
    except subprocess.TimeoutExpired:
        return None, "请求超时"
    except Exception as e:
        return None, str(e)


def parse_text_output(raw):
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(data, dict) and "content" in data:
            content = data["content"]
            if isinstance(content, list):
                texts = [b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text"]
                if texts:
                    return "\n\n".join(texts)
            if isinstance(content, str):
                return content
        if isinstance(data, list):
            texts = [b["text"] for b in data if isinstance(b, dict) and b.get("type") == "text"]
            if texts:
                return "\n\n".join(texts)
        if isinstance(data, dict):
            return data.get("content", raw)
        return raw
    except Exception:
        return raw


def add_task(task_type, label, args, timeout=120):
    """Add a task to the queue."""
    task = {
        "id": f"task_{len(st.session_state.tasks)}_{int(time.time())}",
        "type": task_type,
        "label": label,
        "args": args,
        "timeout": timeout,
        "status": "pending",
        "error": None,
        "result": None,
        "output_file": "",
        "output_files": [],
        "created_at": datetime.now().strftime("%H:%M:%S"),
    }
    st.session_state.tasks.append(task)
    return task


# ═══════════════════ UI ═══════════════════

st.title("🎨 MiniMax Studio")
st.caption("AI 文本 · 图片 · 语音 · 音乐 — 一站式创作")

# Sidebar: task summary
st.sidebar.header("⚙️ 状态")
tasks_pending = sum(1 for t in st.session_state.tasks if t["status"] in ("pending", "processing"))
tasks_done = sum(1 for t in st.session_state.tasks if t["status"] == "done")
tasks_failed = sum(1 for t in st.session_state.tasks if t["status"] == "failed")
st.sidebar.metric("待处理", tasks_pending)
st.sidebar.metric("已完成", tasks_done)
st.sidebar.metric("失败", tasks_failed)
st.sidebar.markdown(f"输出: `{OUT_DIR}`")

# Process pending tasks
check_tasks()

# ─── Tabs ───
tab_names = [
    "💬 文本", "🖼️ 图片生成", "👁️ 图片理解",
    "🔊 语音合成", "🎵 音乐生成", "🎤 翻唱",
    "🎙️ 录音创作", "📋 任务队列", "📁 生成结果"
]
tabs = st.tabs(tab_names)
tab1, tab2, tab3, tab4, tab5, tab6, tab7, tab8, tab9 = tabs


# ═══════════════ Tab 1: Text Chat ═══════════════
with tab1:
    st.subheader("M2.7 文本对话")
    c1, c2 = st.columns([3, 1])
    with c2:
        system = st.text_input("系统提示词", placeholder="(可选)", key="txt_sys")
    with c1:
        msg = st.text_area("消息", placeholder="输入内容...", height=80, label_visibility="collapsed", key="txt_msg")

    if st.button("发送", key="txt_btn", use_container_width=True):
        if msg.strip():
            args = ["text", "chat", "--message", msg]
            if system.strip():
                args += ["--system", system]
            add_task("text", f"文本: {msg[:30]}...", args, timeout=60)
            st.rerun()

    # Show latest text result
    text_tasks = [t for t in st.session_state.tasks if t["type"] == "text" and t["status"] == "done"]
    if text_tasks:
        with st.expander(f"📝 最近对话 ({len(text_tasks)} 条)", expanded=True):
            for t in reversed(text_tasks[-3:]):
                st.caption(f"🕐 {t['created_at']} — {t['label']}")
                st.markdown(parse_text_output(t["result"]))


# ═══════════════ Tab 2: Image Generation ═══════════════
with tab2:
    st.subheader("图片生成 (image-01)")
    img_prompt = st.text_input("画面描述", placeholder="一只猫在太空站里喝咖啡", key="img_prompt")
    n_images = st.slider("数量", 1, 4, 1, key="img_n")

    if st.button("加入任务队列", key="img_btn", use_container_width=True):
        if img_prompt.strip():
            ts = int(time.time())
            out_path = os.path.join(OUT_DIR, f"image_{ts}")
            add_task("image", f"图片: {img_prompt[:30]}...",
                     ["image", img_prompt, "--n", str(n_images), "--out", out_path], timeout=90)
            st.rerun()

    # Show latest images
    img_tasks = [t for t in st.session_state.tasks if t["type"] == "image" and t["status"] == "done"]
    if img_tasks:
        latest = img_tasks[-1]
        files = latest.get("output_files", [])
        if not files:
            # fallback: glob
            import re
            base = os.path.join(OUT_DIR, "image")
            files = sorted(glob.glob(base + "*"))
            files = [f for f in files if not f.endswith(".mp3")]
        if files:
            st.caption(f"🕐 {latest['created_at']} — {latest['label']}")
            cols = st.columns(min(len(files), 4))
            for i, f in enumerate(files[-8:]):
                cols[i % 4].image(f, use_container_width=True)


# ═══════════════ Tab 3: Vision ═══════════════
with tab3:
    st.subheader("图片理解")
    vis_file = st.file_uploader("上传图片", type=["jpg", "jpeg", "png", "gif", "webp"], key="vis_file")
    if vis_file:
        st.image(vis_file, width=300)

    if st.button("分析图片", key="vis_btn", use_container_width=True):
        if vis_file:
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
                f.write(vis_file.read())
                tmp_path = f.name
            out, err = run_mmx(["vision", tmp_path], timeout=30)
            os.unlink(tmp_path)
            if err:
                st.error(err)
            else:
                try:
                    data = json.loads(out)
                    st.markdown(data.get("content", out))
                except:
                    st.markdown(out)


# ═══════════════ Tab 4: Speech ═══════════════
with tab4:
    st.subheader("语音合成")
    sp_text = st.text_area("文本", placeholder="输入要朗读的文字...", height=100, key="sp_text")
    c1, c2 = st.columns(2)
    with c1:
        voice = st.selectbox("音色", [
            "female-yujie", "female-shaonv", "female-chengshu", "female-tianmei",
            "male-qn-qingse", "male-qn-jingying", "male-qn-badao", "male-qn-daxuesheng",
            "clever_boy", "cute_boy", "lovely_girl", "junlang_nanyou",
            "tianxin_xiaoling", "qiaopi_mengmei", "wumei_yujie"
        ], key="sp_voice")
    with c2:
        speed = st.slider("语速", 0.5, 2.0, 1.0, 0.1, key="sp_speed")

    if st.button("加入任务队列", key="sp_btn", use_container_width=True):
        if sp_text.strip():
            ts = int(time.time())
            out_path = os.path.join(OUT_DIR, f"speech_{ts}.mp3")
            add_task("speech", f"语音: {sp_text[:30]}...", [
                "speech", "synthesize", "--text", sp_text,
                "--voice", voice, "--speed", str(speed), "--out", out_path
            ], timeout=60)
            st.rerun()


# ═══════════════ Tab 5: Music ═══════════════
with tab5:
    st.subheader("音乐生成")
    mu_prompt = st.text_input("风格描述", value="轻快的电子流行音乐", key="mu_prompt")
    mu_lyrics = st.text_area("歌词", placeholder="[verse] 歌词...\n[chorus] 副歌...", height=100, key="mu_lyrics")
    mu_vocals = st.text_input("人声描述 (可选)", placeholder="温暖男声 / 明亮女高音 / 男女对唱", key="mu_vocals")
    c3, c4 = st.columns(2)
    with c3:
        instrumental = st.checkbox("纯音乐（无歌词）", key="mu_inst")
    with c4:
        lyrics_opt = st.checkbox("AI 自动写歌词", key="mu_ai_lyrics")

    if st.button("加入任务队列", key="mu_btn", use_container_width=True):
        if mu_prompt.strip():
            ts = int(time.time())
            out_path = os.path.join(OUT_DIR, f"music_{ts}.mp3")
            args = ["music", "generate", "--prompt", mu_prompt, "--out", out_path]
            if instrumental:
                args.append("--instrumental")
            elif lyrics_opt:
                args.append("--lyrics-optimizer")
            elif mu_lyrics.strip():
                args += ["--lyrics", mu_lyrics]
            if mu_vocals.strip():
                args += ["--vocals", mu_vocals]
            add_task("music", f"音乐: {mu_prompt[:30]}...", args, timeout=180)
            st.rerun()


# ═══════════════ Tab 6: Cover ═══════════════
with tab6:
    st.subheader("翻唱")
    cv_method = st.radio("音频来源", ["上传文件", "录音"], horizontal=True, key="cv_method")
    if cv_method == "录音":
        cv_audio = st.audio_input("点击录音", key="cv_rec")
    else:
        cv_audio = st.file_uploader("上传原曲", type=["mp3", "wav", "flac", "m4a"], key="cv_file")
    if cv_audio:
        st.audio(cv_audio)
    cv_style = st.text_input("目标风格", value="硬摇滚，电吉他强力和弦，有力鼓点", key="cv_style")

    if st.button("加入任务队列", key="cv_btn", use_container_width=True):
        if cv_audio and cv_style.strip():
            ts = int(time.time())
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                f.write(cv_audio.read() if hasattr(cv_audio, 'read') else cv_audio)
                tmp = f.name
            out_path = os.path.join(OUT_DIR, f"cover_{ts}.mp3")
            args = ["music", "cover", "--prompt", cv_style, "--audio-file", tmp, "--out", out_path]
            task = add_task("cover", f"翻唱: {cv_style[:30]}...", args, timeout=180)
            task["_cleanup"] = tmp
            st.rerun()


# ═══════════════ Tab 7: Voice Studio ═══════════════
with tab7:
    st.subheader("🎙️ 录音创作")
    mode = st.radio("模式", ["🎤 录音翻唱 — 录一段，换风格", "🎵 录音生成音乐 — 根据录音风格生成新歌"],
                    horizontal=True, key="rec_mode")
    st.markdown("---")
    rec_audio = st.audio_input("🎙️ 点击录音（最长 60 秒）", key="studio_rec")
    if rec_audio:
        st.audio(rec_audio)
        st.success(f"✅ 已录制 ({len(rec_audio.getvalue()) // 1024} KB)")

    if mode == "🎤 录音翻唱 — 录一段，换风格":
        rec_style = st.text_input("翻唱风格", value="流行歌曲，专业制作，清晰人声", key="rec_style")
        if st.button("加入任务队列", key="rec_cover", use_container_width=True):
            if rec_audio and rec_style.strip():
                ts = int(time.time())
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                    f.write(rec_audio.getvalue())
                    tmp = f.name
                out_path = os.path.join(OUT_DIR, f"voice_cover_{ts}.mp3")
                args = ["music", "cover", "--prompt", rec_style, "--audio-file", tmp, "--out", out_path]
                task = add_task("cover", f"录音翻唱: {rec_style[:30]}...", args, timeout=180)
                task["_cleanup"] = tmp
                st.rerun()
    else:
        rec_desc = st.text_input("描述歌曲风格", value="根据录音旋律，生成一首完整的流行歌曲", key="rec_desc")
        rec_lyrics = st.text_area("歌词（可选，留空自动生成）",
                                  placeholder="[verse] ...\n[chorus] ...", height=80, key="rec_lyrics")
        if st.button("加入任务队列", key="rec_gen", use_container_width=True):
            if rec_audio and rec_desc.strip():
                ts = int(time.time())
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                    f.write(rec_audio.getvalue())
                    tmp = f.name
                out_path = os.path.join(OUT_DIR, f"voice_music_{ts}.mp3")
                args = ["music", "generate", "--prompt", rec_desc, "--out", out_path]
                if rec_lyrics.strip():
                    args += ["--lyrics", rec_lyrics]
                else:
                    args.append("--lyrics-optimizer")
                task = add_task("music", f"录音作曲: {rec_desc[:30]}...", args, timeout=180)
                task["_cleanup"] = tmp
                st.rerun()


# ═══════════════ Tab 8: Task Queue ═══════════════
with tab8:
    st.subheader("📋 任务队列")
    if not st.session_state.tasks:
        st.info("暂无任务，去其他标签页创建吧")
    else:
        for task in reversed(st.session_state.tasks):
            status_icon = {"pending": "⏳", "processing": "🔄", "done": "✅", "failed": "❌"}
            icon = status_icon.get(task["status"], "❓")
            with st.container():
                c1, c2, c3 = st.columns([4, 1, 1])
                with c1:
                    st.markdown(f"{icon} **{task['label']}**")
                    st.caption(f"🕐 {task['created_at']} · 类型: {task['type']} · 状态: {task['status']}")
                with c2:
                    if task["status"] == "failed":
                        st.error(task.get("error", "未知错误"))
                with c3:
                    if task.get("output_file") and os.path.exists(task["output_file"]):
                        if task["output_file"].endswith((".mp3", ".wav")):
                            st.audio(task["output_file"])
                        elif task["output_file"].endswith((".jpg", ".png", ".jpeg", ".webp")):
                            st.image(task["output_file"], width=200)
                st.divider()

    if st.button("🗑️ 清除已完成任务", key="clear_done"):
        st.session_state.tasks = [t for t in st.session_state.tasks if t["status"] not in ("done", "failed")]
        st.rerun()


# ═══════════════ Tab 9: Results Gallery ═══════════════
with tab9:
    st.subheader("📁 生成结果")

    # Scan output directory
    all_files = []
    for ext in ["*.jpg", "*.jpeg", "*.png", "*.webp", "*.mp3", "*.wav"]:
        all_files.extend(glob.glob(os.path.join(OUT_DIR, ext)))
    all_files.sort(key=os.path.getmtime, reverse=True)

    if not all_files:
        st.info("暂无生成结果，生成内容会自动出现在这里")
    else:
        st.caption(f"共 {len(all_files)} 个文件")

        # Filter
        filter_type = st.radio("筛选", ["全部", "🖼️ 图片", "🎵 音频"], horizontal=True, key="filter_type")
        if filter_type == "🖼️ 图片":
            display_files = [f for f in all_files if f.endswith((".jpg", ".jpeg", ".png", ".webp"))]
        elif filter_type == "🎵 音频":
            display_files = [f for f in all_files if f.endswith((".mp3", ".wav"))]
        else:
            display_files = all_files

        # Display
        if display_files:
            cols = st.columns(3)
            for i, fpath in enumerate(display_files[:30]):
                fname = os.path.basename(fpath)
                mtime = datetime.fromtimestamp(os.path.getmtime(fpath)).strftime("%m-%d %H:%M")
                with cols[i % 3]:
                    if fpath.endswith((".jpg", ".jpeg", ".png", ".webp")):
                        st.image(fpath, use_container_width=True)
                    else:
                        st.audio(fpath)
                    st.caption(f"{fname}\n{mtime} · {os.path.getsize(fpath) // 1024}KB")

    if st.button("🗑️ 清空输出目录", key="clear_output"):
        for f in all_files:
            try:
                os.remove(f)
            except:
                pass
        st.rerun()


# ═══════════════════ Auto-refresh ═══════════════════
# Clean up temp files from completed tasks
for task in st.session_state.tasks:
    if task["status"] in ("done", "failed") and task.get("_cleanup"):
        try:
            os.unlink(task["_cleanup"])
            task["_cleanup"] = None
        except:
            pass

# Auto-rerun if there are processing tasks (to show results)
if any(t["status"] == "processing" for t in st.session_state.tasks):
    time.sleep(2)
    st.rerun()
