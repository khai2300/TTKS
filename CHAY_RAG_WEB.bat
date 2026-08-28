@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
	echo Đang tạo môi trường Python .venv...
	py -m venv .venv
	if errorlevel 1 (
		echo Không tạo được .venv. Hãy cài Python và thử lại.
		pause
		exit /b 1
	)
	".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
echo Đang khởi động RAG Web tại http://127.0.0.1:8002
".venv\Scripts\python.exe" web_app.py --port 8002
pause

