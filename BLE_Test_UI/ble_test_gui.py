import asyncio
import queue
import threading
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ble_test_session import Session


class App:
    def __init__(self, root):
        self.root = root
        self.root.title('RELA BLE 测试上位机')
        self.root.geometry('800x690')
        self.root.minsize(640, 620)
        self.events = queue.Queue()
        self.loop = None
        self.thread = None
        self.session = None
        self.file = None
        self.cancelled = False
        self.busy = False
        self.ready = False
        self.devices = {}
        self.build()
        self.root.after(100, self.poll)

    def build(self):
        self.root.configure(background='#edf1f6')
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('TFrame', background='#edf1f6')
        style.configure('Card.TFrame', background='#ffffff')
        style.configure('Card.TLabel', background='#ffffff', foreground='#253550')
        style.configure('Title.TLabel', background='#edf1f6', foreground='#182840', font=('Microsoft YaHei UI', 18, 'bold'))
        style.configure('Subtitle.TLabel', background='#edf1f6', foreground='#526580')
        style.configure('Section.TLabel', background='#ffffff', foreground='#182840', font=('Microsoft YaHei UI', 11, 'bold'))
        style.configure('TButton', padding=(9, 5))
        style.configure('Primary.TButton', background='#2458b5', foreground='white')
        style.map('Primary.TButton', background=[('disabled', '#d9e2ef'), ('active', '#194994')],
                  foreground=[('disabled', '#566982')])
        style.configure('Stop.TButton', foreground='#a32230')

        page = ttk.Frame(self.root, padding=16)
        page.pack(fill='both', expand=True)
        ttk.Label(page, text='RELA  ·  蓝牙调试台', style='Title.TLabel').pack(anchor='w')
        ttk.Label(page, text='单行命令与 G-code 文件上传 · 自动封装二进制帧', style='Subtitle.TLabel').pack(anchor='w', pady=(2, 12))

        def card(title):
            panel = ttk.Frame(page, padding=(12, 8), style='Card.TFrame')
            panel.pack(fill='x', pady=(0, 8))
            ttk.Label(panel, text=title, style='Section.TLabel').pack(anchor='w', pady=(0, 5))
            return panel

        connection = card('01   设备连接')
        top = ttk.Frame(connection, style='Card.TFrame')
        top.pack(fill='x')
        self.device = ttk.Combobox(top, state='readonly', width=48)
        self.device.pack(side='left', fill='x', expand=True)
        self.scan_button = ttk.Button(top, text='搜索 RELA', command=self.scan)
        self.scan_button.pack(side='left', padx=5)
        self.connect_button = ttk.Button(top, text='连接', command=self.connect)
        self.connect_button.pack(side='left')
        self.connection_label = ttk.Label(connection, text='未连接 · 请先搜索设备', style='Card.TLabel')
        self.connection_label.pack(anchor='w', pady=(4, 0))

        commands = card('02   单行命令')
        command = ttk.Frame(commands, style='Card.TFrame')
        command.pack(fill='x')
        self.command = ttk.Entry(command)
        self.command.insert(0, 'STATUS')
        self.command.pack(side='left', fill='x', expand=True)
        self.send_button = ttk.Button(command, text='发送单行', command=self.send_command, state='disabled')
        self.send_button.pack(side='left', padx=5)
        self.command.bind('<Return>', lambda _event: self.send_command())
        presets = ttk.Frame(commands, style='Card.TFrame')
        presets.pack(fill='x', pady=(4, 0))
        ttk.Label(presets, text='填入命令：', style='Card.TLabel').pack(side='left')
        for text in ('STATUS', 'XYZERO', 'EN1', 'EN0'):
            ttk.Button(presets, text=text, command=lambda value=text: self.set_command(value)).pack(side='left', padx=(0, 5))

        job = card('03   文件任务')
        selection = ttk.Frame(job, style='Card.TFrame')
        selection.pack(fill='x')
        self.file_label = ttk.Label(selection, text='未选择 G-code 文件', style='Card.TLabel')
        self.file_label.pack(side='left', fill='x', expand=True)
        self.file_button = ttk.Button(selection, text='选择 G-code…', command=self.choose_file)
        self.file_button.pack(side='right')
        self.progress = ttk.Progressbar(job, maximum=1)
        self.progress.pack(fill='x', pady=6)
        actions = ttk.Frame(job, style='Card.TFrame')
        actions.pack(fill='x')
        self.job_label = ttk.Label(actions, text='上传不会自动启动', style='Card.TLabel')
        self.job_label.pack(side='left', fill='x', expand=True)
        self.upload_button = ttk.Button(actions, text='上传文件', command=self.upload, state='disabled', style='Primary.TButton')
        self.upload_button.pack(side='left', padx=(0, 5))
        self.start_button = ttk.Button(actions, text='启动当前任务', command=self.start_job, state='disabled')
        self.start_button.pack(side='left', padx=(0, 5))
        self.stop_button = ttk.Button(actions, text='停止 / 取消', command=self.cancel, state='disabled', style='Stop.TButton')
        self.stop_button.pack(side='left')

        console = card('04   设备回执')
        console.pack_configure(fill='both', expand=True, pady=0)
        output = ttk.Frame(console, style='Card.TFrame')
        output.pack(fill='both', expand=True)
        scrollbar = ttk.Scrollbar(output)
        scrollbar.pack(side='right', fill='y')
        self.log = tk.Text(output, height=5, state='disabled', wrap='word', background='#172337',
                           foreground='#e2eaf7', padx=8, pady=6, relief='flat', yscrollcommand=scrollbar.set)
        self.log.pack(side='left', fill='both', expand=True)
        scrollbar.configure(command=self.log.yview)

    def set_command(self, text):
        self.command.delete(0, 'end')
        self.command.insert(0, text)
        self.command.focus_set()

    def write(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', f'{datetime.now():%H:%M:%S}  {text}\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def post(self, kind, value=None):
        self.events.put((kind, value))

    def refresh(self):
        connected = self.session is not None
        self.scan_button.configure(state='disabled' if self.busy or connected else 'normal')
        self.file_button.configure(state='disabled' if self.busy else 'normal')
        self.stop_button.configure(state='normal' if connected else 'disabled')
        self.connect_button.configure(text='断开' if connected else '连接', state='disabled' if self.busy else 'normal')
        self.send_button.configure(state='normal' if connected and not self.busy else 'disabled')
        self.upload_button.configure(state='normal' if connected and self.file and not self.busy else 'disabled')
        self.start_button.configure(state='normal' if connected and not self.busy else 'disabled')

    def run_async(self, operation, exclusive=True):
        if exclusive:
            if self.busy:
                return
            self.busy = True
            self.refresh()
        if self.loop is None:
            self.loop = asyncio.new_event_loop()
            self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
            self.thread.start()
        future = asyncio.run_coroutine_threadsafe(operation(), self.loop)
        future.add_done_callback(lambda item: self.post('future', (item, exclusive)))

    def scan(self):
        async def operation():
            from bleak import BleakScanner

            self.post('log', '正在搜索 BLE 设备…')
            found = await BleakScanner.discover(timeout=5, return_adv=True)
            self.post('devices', [device for device, advertisement in found.values()
                                  if advertisement.local_name == 'RELA' or device.name == 'RELA'])
        self.run_async(operation)

    def connect(self):
        if self.session:
            if messagebox.askyesno('断开 BLE', '断开不会停止正在运行的任务。确定断开？'):
                session = self.session
                self.run_async(session.client.disconnect)
            return
        device = self.devices.get(self.device.get())
        if not device:
            messagebox.showwarning('提示', '请先搜索并选择 RELA 设备')
            return

        async def operation():
            from bleak import BleakClient

            def disconnected(_client):
                session.fail('BLE 已断开')
                self.post('disconnected', session)

            client = BleakClient(device, disconnected_callback=disconnected, timeout=10)
            session = Session(client, lambda text: self.post('log', text))
            try:
                await client.connect()
                await session.prepare()
            except Exception:
                if client.is_connected:
                    await client.disconnect()
                raise
            self.post('connected', session)
            self.post('log', f'已连接，MTU={client.mtu_size}，可用载荷={session.payload_limit} 字节')
        self.run_async(operation)

    def choose_file(self):
        filename = filedialog.askopenfilename(filetypes=[('G-code', '*.gcode *.gc *.nc'), ('所有文件', '*.*')])
        if filename:
            self.file = Path(filename)
            self.ready = False
            self.file_label.configure(text=self.file.name)
            self.progress.configure(value=0)
            self.job_label.configure(text='文件已选择，尚未上传')
            self.refresh()

    def send_command(self):
        if self.busy:
            return
        text = self.command.get().strip()
        if not self.session:
            messagebox.showwarning('提示', '请先连接设备')
            return
        session = self.session
        self.run_async(lambda: session.command(text))

    def upload(self):
        if not self.session or not self.file:
            messagebox.showwarning('提示', '请先连接设备并选择 G-code 文件')
            return
        try:
            data = self.file.read_bytes()
        except OSError as error:
            messagebox.showerror('读取失败', str(error))
            return
        self.cancelled = False
        self.ready = False
        self.job_label.configure(text='正在上传…')
        session, filename = self.session, self.file.name
        self.progress.configure(value=0, maximum=max(1, len(data)))

        def progress(done, total):
            self.post('progress', (done, total))

        def cancelled():
            return self.cancelled

        async def operation():
            self.post('log', f'开始上传 {filename}（{len(data)} 字节）')
            if await session.upload(data, progress, cancelled):
                self.post('ready', (session, filename))
                self.post('log', '上传完成：READY；尚未启动')
        self.run_async(operation)

    def start_job(self):
        if self.session and messagebox.askyesno('启动任务', '启动设备上当前保存的任务。已确认路径、工件零点和本地停机手段？'):
            session = self.session
            self.ready = False
            async def operation():
                await session.request(0x13, expected='STARTED')
                self.post('job_status', '设备已接受启动')
            self.run_async(operation)

    def cancel(self):
        self.cancelled = True
        self.ready = False
        if self.session:
            self.job_label.configure(text='正在请求停止…')
        self.refresh()
        if self.session:
            session = self.session
            async def operation():
                await session.request(0x14, expected='OK')
                self.post('job_status', '设备已确认停止请求')
            self.run_async(operation, exclusive=False)

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'log':
                    self.write(value)
                    if value == '← [0] JOB DONE':
                        self.job_label.configure(text='任务完成')
                elif kind == 'devices':
                    self.devices = {f'RELA [{item.address}]': item for item in value}
                    self.device['values'] = list(self.devices)
                    if self.device['values']: self.device.current(0)
                    self.write(f'找到 {len(value)} 个设备')
                elif kind == 'progress' and not self.cancelled:
                    self.progress.configure(value=value[0], maximum=value[1])
                    self.job_label.configure(text=f'已确认 {value[0]:,} / {value[1]:,} 字节')
                elif kind == 'connected':
                    if not value.failure:
                        self.session = value
                        self.connection_label.configure(text=f'已连接 · ATT MTU {value.client.mtu_size}')
                    self.refresh()
                elif kind == 'disconnected' and value is self.session:
                    self.session = None
                    self.ready = False
                    self.connection_label.configure(text='已断开 · BLE 断开不等于停机')
                    self.job_label.configure(text='设备任务状态未知，请先查询')
                    self.write('BLE 已断开。断开不等于停机。')
                    self.refresh()
                elif kind == 'ready':
                    session, filename = value
                    self.ready = session is self.session and not self.cancelled and self.file.name == filename
                    if self.ready:
                        self.job_label.configure(text='READY · 已上传，尚未启动')
                    self.refresh()
                elif kind == 'job_status' and self.session:
                    self.job_label.configure(text=value)
                elif kind == 'future':
                    future, exclusive = value
                    if exclusive:
                        self.busy = False
                        self.refresh()
                    error = future.exception()
                    if error:
                        self.write(f'错误：{error}')
                        if isinstance(error, ModuleNotFoundError) and error.name == 'bleak':
                            messagebox.showerror('缺少蓝牙依赖', '请先运行：python -m pip install -r requirements.txt')
        except queue.Empty:
            pass
        self.root.after(100, self.poll)


if __name__ == '__main__':
    root = tk.Tk()
    App(root)
    root.mainloop()
