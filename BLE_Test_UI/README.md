# RELA 蓝牙调试台

独立的桌面联调工具。不修改固件、正式上位机或现有串口测试界面。

在仓库根目录安装一次依赖：`python -m pip install -r BLE_Test_UI/requirements.txt`。Windows 上双击 `launch.cmd` 打开界面，也可运行 `python BLE_Test_UI/ble_test_gui.py`。

1. 点「搜索 RELA」，选中设备后点「连接」。
2. 文本框输入 `STATUS` 后点「发送单行」或按回车。快捷按钮只填入命令，不直接发送。
3. 点「选择 G-code…」和「上传文件」，查看进度及设备回执。收到 `READY` 也不会自动启动。
4. 「启动当前任务」启动设备 Flash 中当前保存的任务；不要求本次连接刚刚上传过文件。确认路径、工件零点、使能状态和独立停机手段后再点击。断开蓝牙不会停止已启动的文件任务。
