"""Generate the Windows quick-start guide, separate from user documents."""
import os
import sys
from pathlib import Path
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

version, output = sys.argv[1:]
for name, file in [('Body','segoeui.ttf'), ('Bold','segoeuib.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(Path(os.environ['WINDIR'])/'Fonts'/file)))
w, h = A4
pdf = Canvas(output, pagesize=A4)
pdf.setTitle('Анонимайзер PDF • ' + version)
pdf.setAuthor('Anonymizer PDF')
ink, mint, teal = '#11283A', '#61E0C3', '#006B60'


def label(x,y,value,size=11,font='Body',color=ink):
    pdf.setFillColor(HexColor(color))
    pdf.setFont(font,size)
    pdf.drawString(x,y,value)


def start(page, title):
    pdf.setFillColor(HexColor(ink))
    pdf.rect(0,h-130,w,130,fill=1,stroke=0)
    label(40,h-42,'АНОНИМАЙЗЕР PDF     /     '+version,11,'Bold',mint)
    label(40,h-89,title,26,'Bold','#FFFFFF')
    pdf.setStrokeColor(HexColor('#CBDADF'))
    pdf.line(40,52,w-40,52)
    label(40,31,'Windows x64     •     Локальная обработка',10,'Body','#476577')
    label(w-73,31,str(page)+' / 3',10,'Bold',teal)
    return h-169


def step(y, number, title, text):
    pdf.setFillColor(HexColor('#DFF4F0'))
    pdf.circle(55,y+4,15,fill=1,stroke=0)
    label(51,y,str(number),12,'Bold',teal)
    label(83,y,title,15,'Bold')
    y -= 22
    for line in simpleSplit(text,'Body',11.5,w-123):
        label(83,y,line,11.5)
        y -= 16
    return y-23


def finish(y, title, text):
    lines = simpleSplit(text,'Body',11,w-115)
    top = min(y+14,175)
    bottom = top-51-15*len(lines)
    if bottom < 59:
        raise ValueError('Page content overlaps footer')
    pdf.setFillColor(HexColor('#FFF2D9'))
    pdf.roundRect(40,bottom,w-80,top-bottom,9,fill=1,stroke=0)
    label(56,top-22,title,12,'Bold','#774611')
    for i,line in enumerate(lines):
        label(56,top-42-i*15,line)
    pdf.showPage()


y = start(1,'Установка и обновление')
y = step(y,1,'Проверьте компьютер',
    'Windows 10 или 11 x64, .NET Framework 4.8 и Microsoft Visual C++ Redistributable 2015–2022 x64. Рекомендуется 16 ГБ оперативной памяти и 5 ГБ свободного места с запасом для копий PDF.')
y = step(y,2,'Подготовьте установщик',
    'Перенесите AnonymizerPDF-Setup-'+version+'.exe на компьютер. Модель RuBERT, Python и языки распознавания входят в комплект. Системные компоненты Windows при необходимости установите отдельно.')
y = step(y,3,'Установите программу',
    'Запустите файл и следуйте указаниям мастера. По желанию создайте ярлык на рабочем столе. Откройте программу из меню «Пуск». Кнопка «?» в верхней панели показывает номер версии.')
y = step(y,4,'Начните с пробного файла',
    'Выберите PDF с вымышленными данными. Отключите интернет и пройдите шаги на второй странице. При первом поиске программа загружает модель с диска в оперативную память.')
y = step(y,5,'Обновление и удаление',
    'Сохраните копию и закройте программу. Для обновления запустите следующий установщик в той же папке. Для удаления откройте «Параметры» Windows, затем «Приложения» и выберите «Анонимайзер PDF». Версия 0.1 остаётся отдельно.')
finish(y,'Храните документы отдельно от программы',
    'Выбирайте локальную папку без облачной синхронизации. Рабочие правки не сохраняются между запусками. У бета-сборки нет цифровой подписи.')

y = start(2,'PDF и изображения')
y = step(y,1,'Откройте файл и укажите категории',
    'Перетащите в окно PDF, JPG, PNG, WebP, BMP, TIFF или статический GIF. По умолчанию выбраны ФИО, серия и номер паспорта. Для имён в названиях улиц включите «Адреса и места».')
y = step(y,2,'Запустите поиск',
    'Нажмите «Найти данные». Проверьте ориентацию сканов. Если страница повёрнута, исправьте поворот и повторите поиск. При изменении категорий также запустите поиск заново.')
y = step(y,3,'Проверьте каждую страницу',
    'Выбирайте миниатюры слева или используйте Page Up и Page Down. На вкладке «Маски» щёлкните по группе для перехода к ней. Кнопка «Оригинал» временно скрывает маски. Вернитесь к маскам для правки.')
y = step(y,4,'Исправьте пропуски',
    'Обведите мышью нужный фрагмент. Тяните центр маски для перемещения или угол для изменения размера. Delete удаляет выбранную маску, Ctrl+Z отменяет правку. Нажмите «Отметить» после проверки страницы.')
y = step(y,5,'Сохраните и откройте копию',
    'Нажмите Ctrl+S и выберите новое имя без персональных данных. Одиночное изображение можно сохранить в PNG, JPEG, WebP, BMP, TIFF или PDF. Многостраничный TIFF сохраняется целиком в PDF.')
finish(y,'Перед передачей проверьте результат',
    'Поиск может пропустить данные. Проверьте страницы без совпадений. Лица, подписи, печати и QR-коды закройте вручную.')

y = start(3,'Текст и аудиозаписи')
y = step(y,1,'Для документа выберите вкладку «Текст»',
    'Откройте TXT, MD, LOG или DOCX. Сверьте основной текст и порядок строк таблиц. Форматирование, рисунки, комментарии и колонтитулы Word не переносятся. Для работы с документами переходите к шагу 4.')
y = step(y,2,'Для MP3 и WAV установите аудиомодуль',
    'Нужны Python 3.12 x64, PowerShell 7 и интернет на время загрузки. В папке установленной программы откройте PowerShell. Выполните команду из файла «Инструкция.txt» в разделе «Аудиозаписи».')
y = step(y,3,'Сверьте расшифровку со звуком',
    'Откройте запись и нажмите «Распознать речь». Основная модель — Whisper Large-v3 Turbo. Для быстрого черновика выберите GigaAM-v4. Проверьте спорные фразы и номера участников по записи.')
y = step(y,4,'Обезличьте текст',
    'Выберите категории и нажмите «Обезличить текст». Во вкладке «Для экспорта» проверьте подсказки. Чтобы закрыть пропуск, выделите фрагмент и нажмите «Скрыть выделение».')
y = step(y,5,'Сохраните отдельный файл',
    'Отметьте «Проверил текст для экспорта» и сохраните копию в TXT или DOCX. После изменения исходного текста или категорий повторите обезличивание.')
finish(y,'Передавайте только проверенную копию',
    'Программа не изменяет звук в аудиозаписи. В исходном файле и черновике могут оставаться персональные данные.')
pdf.save()
