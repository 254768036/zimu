#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
字幕检测程序 v3.0 - 混合人工审核版
"""
import os
import sys
import json
import base64
import requests
import subprocess
import tempfile
import datetime
import time
import threading
from pathlib import Path
from tkinter import *
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk

if sys.platform == "win32":
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer)
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer)

def load_config():
    config_path = Path(__file__).parent / "config.json"
    if config_path.exists():
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

CONFIG = load_config()
API_KEY = CONFIG.get('api_key', '')
BASE_URL = CONFIG.get('base_url', 'https://api.siliconflow.cn/v1')
MODEL = CONFIG.get('model', 'Qwen/Qwen3-Omni-30B-A3B-Instruct')

class ReviewDialog:
    def __init__(self, parent, folder_name, has_frames, no_frames, callback):
        self.callback = callback
        self.parent = parent
        self.top = Toplevel(parent)
        self.top.title(f"人工审核 - {folder_name}")
        self.top.geometry("1000x820")
        self.top.configure(bg="#f5f5f5")
        
        Label(self.top, text=f"请审核: {folder_name}", font=('微软雅黑', 14, 'bold'),
             bg="#f5f5f5", fg="#2c3e50").pack(pady=12)
        
        if has_frames:
            print(f"有字幕截图数量: {len(has_frames)}")
            print(f"前3个路径: {has_frames[:3]}")
            Label(self.top, text=f"AI认为有字幕 ({len(has_frames)}张)", 
                 font=('微软雅黑', 11, 'bold'), bg="#f5f5f5", fg="#27ae60").pack(pady=(12, 5))
            self.show_images(has_frames)
        
        if no_frames:
            print(f"无字幕截图数量: {len(no_frames)}")
            Label(self.top, text=f"AI认为无字幕 ({len(no_frames)}张)", 
                 font=('微软雅黑', 11, 'bold'), bg="#f5f5f5", fg="#e74c3c").pack(pady=5)
            self.show_images(no_frames)
        
        if not has_frames and not no_frames:
            Label(self.top, text="(无截图，将使用AI判断)", 
                 font=('微软雅黑', 12), bg="#f5f5f5", fg="gray").pack(pady=35)
        
        btn_frame = Frame(self.top, bg="#f5f5f5")
        btn_frame.pack(pady=20)
        
        btn1 = Button(btn_frame, text="确认为有字幕 (F1)", font=('微软雅黑', 12), bg="#27ae60", fg="white",
              width=16, height=2, command=lambda: self.on_click("有字幕"))
        btn1.pack(side=LEFT, padx=10)
        btn2 = Button(btn_frame, text="确认为无字幕 (F2)", font=('微软雅黑', 12), bg="#e74c3c", fg="white",
              width=16, height=2, command=lambda: self.on_click("无字幕"))
        btn2.pack(side=LEFT, padx=10)
        btn3 = Button(btn_frame, text="继续截图 (F3)", font=('微软雅黑', 12), bg="#3498db", fg="white",
              width=16, height=2, command=lambda: self.on_click("继续截图"))
        btn3.pack(side=LEFT, padx=10)
        btn4 = Button(btn_frame, text="跳过(用AI结果) (F4)", font=('微软雅黑', 12), bg="#95a5a6", fg="white",
              width=16, height=2, command=lambda: self.on_click("跳过"))
        btn4.pack(side=LEFT, padx=10)
        
        self.top.bind('<F1>', lambda e: self.on_click("有字幕"))
        self.top.bind('<F2>', lambda e: self.on_click("无字幕"))
        self.top.bind('<F3>', lambda e: self.on_click("继续截图"))
        self.top.bind('<F4>', lambda e: self.on_click("跳过"))
        
        self.top.protocol("WM_DELETE_WINDOW", lambda: self.on_click("跳过"))
        self.top.grab_set()
        self.top.attributes('-topmost', True)
        self.top.focus_force()
        self.top.after(100, lambda: self.top.attributes('-topmost', False))
    
    def show_images(self, frames):
        container = Frame(self.top, bg="#f5f5f5")
        container.pack(pady=5, fill=BOTH, expand=True, padx=20)

        canvas = Canvas(container, bg="#333", highlightthickness=0)
        canvas.pack(side=LEFT, fill=BOTH, expand=True)

        v_scroll = Scrollbar(container, orient=VERTICAL, command=canvas.yview)
        v_scroll.pack(side=RIGHT, fill=Y)
        canvas.config(yscrollcommand=v_scroll.set)

        cols = 4
        self.photo_refs = []

        inner = Frame(canvas, bg="#333")
        canvas.create_window((0, 0), window=inner, anchor=NW)

        for idx, img_path in enumerate(frames):
            try:
                img = Image.open(img_path)
                img.thumbnail((170, 170), Image.LANCZOS)
                photo = ImageTk.PhotoImage(img)
                self.photo_refs.append(photo)

                row = idx // cols
                col = idx % cols
                f = Frame(inner, bg="#222", width=180, height=200)
                f.grid(row=row, column=col, padx=5, pady=5)

                img_label = Label(f, image=photo, bg="#000")
                img_label.image = photo
                img_label.pack(fill=BOTH, expand=True)

                fname = os.path.basename(img_path)
                Label(f, text=fname[:20], bg="#222", fg="#888", font=('Arial', 7)).pack()

            except Exception as e:
                print(f"[show_images] 加载失败: {e}")

        inner.update_idletasks()
        bbox = canvas.bbox("all")
        if bbox:
            canvas.configure(scrollregion=bbox)
    
    def on_click(self, result):
        self.top.grab_release()
        self.callback(result)
        self.top.destroy()
        self.parent.after(50, lambda: [self.parent.focus_set(), self.parent.lift()])

class SubtitleDetectorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("字幕检测程序 v3.0")
        self.root.geometry("950x720")
        self.root.configure(bg="#f5f5f5")
        
        self.base_dir = Path(__file__).parent.resolve()
        
        self.all_folders = []
        self.selected_folders = []
        self.results = {}
        self.running = False
        self.stop_flag = threading.Event()
        self.review_mode = BooleanVar(value=True)
        self.review_lock = threading.Lock()
        self.review_result = None
        self.review_done = threading.Event()
        
        self.load_folders(self.base_dir)
        self.setup_ui()
    
    def load_folders(self, base_dir):
        self.base_dir = base_dir
        self.all_folders = []
        for d in base_dir.iterdir():
            if d.is_dir() and d.name not in ['__pycache__', '检测结果', 'temp', 'img_cache', '.git', '新建文件夹']:
                if list(d.rglob("*.mp4")):
                    self.all_folders.append(d)
        self.all_folders.sort(key=lambda x: x.name.lower())
    
    def setup_ui(self):
        main_frame = Frame(self.root, bg="#f5f5f5")
        main_frame.pack(fill=BOTH, expand=True, padx=20, pady=15)
        
        ttk.Label(main_frame, text="字幕检测程序 v3.0 - 混合人工审核版", 
                     font=('微软雅黑', 18, 'bold'), background='#f5f5f5', foreground='#2c3e50').pack(pady=(0, 10))
        
        path_frame = Frame(main_frame, bg="#f5f5f5")
        path_frame.pack(fill=X, pady=(0, 10))
        ttk.Label(path_frame, text="目录:", background='#f5f5f5').pack(side=LEFT)
        self.path_label = ttk.Label(path_frame, text=str(self.base_dir), background='#f5f5f5', foreground='gray')
        self.path_label.pack(side=LEFT, padx=5)
        ttk.Button(path_frame, text="更改", command=self.change_directory).pack(side=LEFT, padx=5)
        
        opt_frame = Frame(main_frame, bg="#f5f5f5")
        opt_frame.pack(fill=X, pady=(0, 10))
        ttk.Checkbutton(opt_frame, text="启用人工审核", variable=self.review_mode).pack(side=LEFT)
        
        btn_frame = Frame(main_frame, bg="#f5f5f5")
        btn_frame.pack(fill=X, pady=(0, 10))
        ttk.Button(btn_frame, text="全选", command=self.select_all).pack(side=LEFT, padx=3)
        ttk.Button(btn_frame, text="取消全选", command=self.deselect_all).pack(side=LEFT, padx=3)
        ttk.Button(btn_frame, text="开始检测", command=self.start_detection).pack(side=RIGHT, padx=3)
        self.stop_btn = ttk.Button(btn_frame, text="停止", command=self.stop_detection, state=DISABLED)
        self.stop_btn.pack(side=RIGHT, padx=3)
        
        split_pane = PanedWindow(main_frame, orient=HORIZONTAL, bg="#f5f5f5")
        split_pane.pack(fill=BOTH, expand=True, pady=10)
        
        left_frame = Frame(split_pane, bg="white", relief=SOLID, borderwidth=1)
        split_pane.add(left_frame, width=380)
        Label(left_frame, text="视频文件夹列表", font=('微软雅黑', 11, 'bold'),
             bg="white", fg="#2c3e50").pack(pady=(8, 5))
        
        ftf = Frame(left_frame, bg="white")
        ftf.pack(fill=BOTH, expand=True, padx=5, pady=5)
        self.folder_tree = ttk.Treeview(ftf, show='tree', selectmode=EXTENDED, height=15)
        self.folder_tree.pack(side=LEFT, fill=BOTH, expand=True)
        scroll_y = ttk.Scrollbar(ftf, orient=VERTICAL, command=self.folder_tree.yview)
        scroll_y.pack(side=RIGHT, fill=Y)
        self.folder_tree.configure(yscrollcommand=scroll_y.set)
        self.update_folder_tree()
        self.folder_tree.bind('<<TreeviewSelect>>', self.on_folder_select)
        
        right_frame = Frame(split_pane, bg="white", relief=SOLID, borderwidth=1)
        split_pane.add(right_frame, width=400)
        Label(right_frame, text="已选文件夹", font=('微软雅黑', 11, 'bold'),
             bg="white", fg="#2c3e50").pack(pady=(8, 5))
        self.selected_tree = ttk.Treeview(right_frame, columns=('序号',), show='', height=15)
        self.selected_tree.column('序号', width=50, anchor=CENTER)
        self.selected_tree.pack(side=LEFT, fill=BOTH, expand=True, padx=5, pady=5)
        scroll_y2 = ttk.Scrollbar(right_frame, orient=VERTICAL, command=self.selected_tree.yview)
        scroll_y2.pack(side=RIGHT, fill=Y)
        self.selected_tree.configure(yscrollcommand=scroll_y2.set)
        
        status_frame = Frame(main_frame, bg="#e8f5e9", relief=SOLID, borderwidth=1)
        status_frame.pack(fill=X, pady=(0, 10))
        self.status_label = ttk.Label(status_frame, text="状态: 就绪", font=('微软雅黑', 10), background='#e8f5e9')
        self.status_label.pack(padx=10, pady=8)
        
        progress_frame = Frame(main_frame, bg="#f5f5f5")
        progress_frame.pack(fill=X)
        self.progress_bar = ttk.Progressbar(progress_frame, mode='determinate', length=400)
        self.progress_bar.pack(fill=X, pady=(0, 5))
        self.progress_text = ttk.Label(progress_frame, text="", font=('微软雅黑', 9), background='#f5f5f5', foreground='gray')
        self.progress_text.pack()
    
    def set_status(self, msg):
        self.status_label.config(text=f"状态: {msg}")
        self.root.update()
    
    def change_directory(self):
        folder = filedialog.askdirectory(title="选择视频目录")
        if folder:
            self.base_dir = Path(folder)
            self.path_label.config(text=str(self.base_dir))
            self.load_folders(self.base_dir)
            self.update_folder_tree()
            self.selected_folders = []
            self.update_selected_tree()
            self.set_status(f"已切换到: {self.base_dir}")
    
    def on_folder_select(self, event):
        selected = self.folder_tree.selection()
        self.selected_folders = []
        for item in selected:
            folder_name = self.folder_tree.item(item, 'text')
            for folder in self.all_folders:
                if folder.name == folder_name:
                    self.selected_folders.append(folder)
                    break
        self.update_selected_tree()
    
    def update_folder_tree(self):
        for item in self.folder_tree.get_children():
            self.folder_tree.delete(item)
        for folder in self.all_folders:
            self.folder_tree.insert('', END, text=folder.name)
    
    def update_selected_tree(self):
        for item in self.selected_tree.get_children():
            self.selected_tree.delete(item)
        for idx, folder in enumerate(self.selected_folders, 1):
            self.selected_tree.insert('', END, values=(idx, folder.name))
    
    def select_all(self):
        self.folder_tree.selection_set(*self.folder_tree.get_children(''))
        self.on_folder_select(None)
    
    def deselect_all(self):
        self.folder_tree.selection_remove(*self.folder_tree.selection())
        self.selected_folders = []
        self.update_selected_tree()
    
    def stop_detection(self):
        self.stop_flag.set()
        self.set_status("已停止")
    
    def get_video(self, folder_path):
        videos = list(folder_path.rglob("*.mp4"))
        return videos[0] if videos else None
    
    def get_duration(self, video_path):
        try:
            cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                   '-of', 'default=noprint_wrappers=1:nokey=1', str(video_path)]
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return float(result.stdout.strip())
        except:
            return 0
    
    def extract_screenshot(self, video_path, timestamp):
        try:
            with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as tmp:
                vf = "eq=contrast=1.3:brightness=0.05"
                cmd = ['ffmpeg', '-ss', timestamp, '-i', str(video_path),
                       '-vf', vf, '-vframes', '1', '-q:v', '2',
                       '-avoid_negative_ts', 'make_zero', '-y', tmp.name]
                subprocess.run(cmd, capture_output=True, check=True)
                if os.path.exists(tmp.name) and os.path.getsize(tmp.name) > 1500:
                    return tmp.name
        except:
            pass
        return None
    
    def check_subtitle_ai(self, image_path, folder_name, retry=3):
        try:
            with open(image_path, 'rb') as f:
                b64 = base64.b64encode(f.read()).decode('utf-8')
            
            prompt = """这是视频截图底部区域。
判断是否有对白字幕。
字幕：底部横向白/黄字，人物对白/旁白。
非字幕：水印、Logo、电视台标、游戏UI、广告、演职员表。
输出JSON: {"has_subtitle": true/false}"""
            
            payload = {
                "model": MODEL,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f'data:image/jpeg;base64,{b64}'}}
                ]}],
                "temperature": 0.1,
                "max_tokens": 30,
                "response_format": {"type": "json_object"}
            }
            
            for attempt in range(retry):
                try:
                    r = requests.post(f'{BASE_URL}/chat/completions',
                                   headers={'Authorization': f'Bearer {API_KEY}', 'Content-Type': 'application/json'},
                                   json=payload, timeout=25)
                    if r.status_code == 200:
                        resp = r.json()['choices'][0]['message']['content'].strip()
                        data = json.loads(resp)
                        return bool(data.get('has_subtitle', False))
                    elif r.status_code == 429:
                        time.sleep(2 ** attempt)
                except:
                    time.sleep(1)
        except:
            pass
        return False
    
    def detect_folder(self, folder_path):
        name = folder_path.name
        self.set_status(f"检测中: {name}")
        
        video = self.get_video(folder_path)
        if not video:
            return {'name': name, 'has': False, 'error': '未找到视频', 'has_frames': [], 'no_frames': [], 'timestamps': []}
        
        duration = self.get_duration(video)
        if duration <= 10:
            return {'name': name, 'has': False, 'error': '视频过短', 'has_frames': [], 'no_frames': [], 'timestamps': []}
        
        start = duration * 0.15
        end = duration * 0.85
        timestamps = [start + (end - start) * i / 9 for i in range(10)]
        
        positive_count = 0
        has_frames = []
        no_frames = []
        
        for i, ts in enumerate(timestamps, 1):
            if self.stop_flag.is_set():
                break
            
            ts_str = f"{int(ts)//3600:02d}:{(int(ts)%3600)//60:02d}:{int(ts)%60:02d}"
            self.set_status(f"截图 {i}/10: {ts_str}")
            
            img = self.extract_screenshot(video, ts_str)
            if not img:
                continue
            
            has_sub = self.check_subtitle_ai(img, name)
            
            if has_sub:
                positive_count += 1
                has_frames.append(img)
            else:
                no_frames.append(img)
            
            self.set_status(f"{name}: {positive_count}/{i}帧确认字幕")
        
        total_checked = len(has_frames) + len(no_frames)
        has_subtitle = (positive_count / total_checked) >= 0.6 if total_checked > 0 else False
        
        return {
            'name': name, 
            'has': has_subtitle, 
            'found': positive_count,
            'has_frames': has_frames,
            'no_frames': no_frames,
            'timestamps': timestamps,
            'folder_path': folder_path
        }
    
    def detect_folder_more(self, folder_path, existing_timestamps=None, count=10):
        import random
        name = folder_path.name
        self.set_status(f"继续截图: {name}")
        
        video = self.get_video(folder_path)
        if not video:
            return {'has_frames': [], 'no_frames': [], 'found': 0, 'timestamps': []}
        
        duration = self.get_duration(video)
        if duration <= 10:
            return {'has_frames': [], 'no_frames': [], 'found': 0, 'timestamps': []}
        
        start = duration * 0.15
        end = duration * 0.85
        all_timestamps = []
        
        has_frames = []
        no_frames = []
        positive_count = 0
        
        for i in range(count * 5):
            if self.stop_flag.is_set():
                break
            
            ts = random.uniform(start, end)
            ts_str = f"{int(ts)//3600:02d}:{(int(ts)%3600)//60:02d}:{int(ts)%60:02d}"
            
            if existing_timestamps:
                skip = False
                for exist_ts in existing_timestamps:
                    if abs(ts - exist_ts) < duration * 0.03:
                        skip = True
                        break
                if skip:
                    continue
            
            self.set_status(f"继续截图 {i+1}: {ts_str}")
            
            img = self.extract_screenshot(video, ts_str)
            if not img:
                continue
            
            has_sub = self.check_subtitle_ai(img, name)
            all_timestamps.append(ts)
            
            if has_sub:
                positive_count += 1
                has_frames.append(img)
            else:
                no_frames.append(img)
            
            if len(has_frames) + len(no_frames) >= count:
                break
            
            self.set_status(f"{name}: 继续 {positive_count}/{len(has_frames)+len(no_frames)}帧确认字幕")
        
        return {
            'has_frames': has_frames,
            'no_frames': no_frames,
            'found': positive_count,
            'timestamps': all_timestamps
        }
    
    def save_result(self, folder_path, result):
        ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        prefix = "有字幕_" if result['has'] else "无字幕_"
        if result.get('error'):
            prefix = f"错误_{result['error']}_"
        result_file = folder_path / f"{prefix}{ts}.txt"
        status = "有字幕" if result['has'] else "无字幕"
        if result.get('error'):
            status = result['error']
        if result.get('state') and '人工' in result['state']:
            status = result['state']
        with open(result_file, 'w', encoding='utf-8') as f:
            f.write(f"字幕检测结果\n{'='*40}\n")
            f.write(f"检测时间: {ts}\n结果: {status}\n")
            if result.get('found') is not None:
                f.write(f"AI确认帧数: {result['found']}/10\n")
    
    def cleanup_frames(self, result):
        for f in result.get('has_frames', []) + result.get('no_frames', []):
            try:
                if os.path.exists(f):
                    os.unlink(f)
            except:
                pass
    
    def start_detection(self):
        if not self.selected_folders:
            messagebox.showwarning("提示", "请先选择文件夹")
            return
        
        self.running = True
        self.stop_flag.clear()
        self.stop_btn.config(state=NORMAL)
        self.progress_bar['maximum'] = len(self.selected_folders)
        self.progress_bar['value'] = 0
        
        threading.Thread(target=self.detect_all, daemon=True).start()
    
    def detect_all(self):
        total = len(self.selected_folders)
        
        for idx, folder in enumerate(self.selected_folders, 1):
            if self.stop_flag.is_set():
                break
            
            self.progress_bar['value'] = idx - 1
            self.progress_text.config(text=f"进度: {idx}/{total}")
            self.root.update()
            
            result = self.detect_folder(folder)
            self.results[folder.name] = result
            
            if self.review_mode.get():
                while True:
                    has_frames = result.get('has_frames', [])
                    no_frames = result.get('no_frames', [])
                    
                    self.review_done.clear()
                    self.root.after(0, lambda fn=folder.name, hf=has_frames, nf=no_frames, fo=folder: 
                        self.show_review_dialog(fn, hf, nf, fo))
                    
                    self.review_done.wait()
                    
                    choice = self.review_result
                    
                    if choice == "继续截图":
                        self.set_status("正在继续截图...")
                        existing_ts = result.get('timestamps', [])
                        more_result = self.detect_folder_more(folder, existing_timestamps=existing_ts, count=10)
                        result['has_frames'].extend(more_result.get('has_frames', []))
                        result['no_frames'].extend(more_result.get('no_frames', []))
                        result['found'] = result.get('found', 0) + more_result.get('found', 0)
                        result['timestamps'].extend(more_result.get('timestamps', []))
                        continue
                    
                    if choice == "有字幕":
                        result["has"] = True
                        result["state"] = "人工确认-有字幕"
                        self.set_status(f"人工确认为有字幕")
                    elif choice == "无字幕":
                        result["has"] = False
                        result["state"] = "人工确认-无字幕"
                        self.set_status(f"人工确认为无字幕")
                    else:
                        result["state"] = f"AI判断-{'有字幕' if result['has'] else '无字幕'}"
                        self.set_status(f"使用AI结果: {'有字幕' if result['has'] else '无字幕'}")
                    
                    self.save_result(folder, result)
                    break
            
            self.cleanup_frames(result)
            self.progress_bar['value'] = idx
            self.progress_text.config(text=f"进度: {idx}/{total}")
        
        self.running = False
        self.stop_btn.config(state=DISABLED)
        self.set_status("检测完成")
        messagebox.showinfo("完成", "全部检测完成！")
    
    def show_review_dialog(self, folder_name, has_frames, no_frames, folder):
        def callback(result):
            self.review_result = result
            self.review_done.set()
        
        ReviewDialog(self.root, folder_name, has_frames, no_frames, callback)

def main():
    root = Tk()
    app = SubtitleDetectorGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()