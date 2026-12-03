@Echo off
chcp 1251
cls & color 0B

cd /d "%~dp0

cd ..
RD /s /q "Не обработанные скрины"
mkdir "Не обработанные скрины"

exit