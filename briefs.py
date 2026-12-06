"""Read the text of one owner-supplied brief. Embedded assets and links stay untouched."""
from io import BytesIO
from pathlib import Path
import subprocess
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

MAX_BYTES = 12 * 1024 * 1024
MAX_CHARS = 45000
WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def checked(text):
    text = text.strip()
    if not text:
        raise ValueError('В файле нет доступного текста. Для скана пришлите версию после OCR или вставьте текст.')
    if len(text) > MAX_CHARS:
        raise ValueError(f'В ТЗ больше {MAX_CHARS} знаков. Пришлите его отдельными разделами.')
    return text


def docx(data):
    with ZipFile(BytesIO(data)) as archive:
        info = archive.getinfo('word/document.xml')
        if info.file_size > 5_000_000:
            raise ValueError('Слишком большой раздел текста в DOCX. Пришлите нужную часть отдельно.')
        xml = archive.read(info)
        if b'<!DOCTYPE' in xml.upper():
            raise ValueError('Неподдерживаемая структура DOCX.')
        body = ElementTree.fromstring(xml).find(WORD + 'body')
        if body is None:
            raise ValueError('Не найден основной текст DOCX.')
        paragraphs = []
        for paragraph in body.iter(WORD+'p'):
            parts = []
            for node in paragraph.iter():
                if node.tag == WORD+'t':
                    parts.append(node.text or '')
                elif node.tag in (WORD+'tab', WORD+'br', WORD+'cr'):
                    parts.append(' ')
            if parts:
                paragraphs.append(''.join(parts))
        has_media = any(name.startswith('word/media/') for name in archive.namelist())
    return '\n'.join(paragraphs), ('В DOCX есть вложенная графика. Разобран только текст.' if has_media else '')


def extract(filename, data):
    if len(data) > MAX_BYTES:
        raise ValueError('Максимальный размер файла ТЗ — 12 МиБ.')
    suffix = Path(filename).suffix.lower()
    note = ''
    try:
        if suffix == '.docx':
            text, note = docx(data)
        elif suffix == '.txt':
            text = data.decode('utf-8-sig')
        elif suffix == '.pdf':
            result = subprocess.run(['pdftotext', '-enc', 'UTF-8', '-layout', '-', '-'], input=data,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15)
            if result.returncode:
                raise ValueError('Не удалось прочитать PDF. Пришлите файл с доступным текстом.')
            text = result.stdout.decode('utf-8')
            note = 'Из PDF прочитан текстовый слой. Изображения и сканы требуют отдельного описания.'
        else:
            raise ValueError('Для разбора доступны DOCX, PDF и TXT в UTF-8.')
    except FileNotFoundError as e:
        raise ValueError('Для PDF установите Poppler на Mac (brew install poppler) или отправьте DOCX/TXT.') from e
    except (BadZipFile, KeyError, ElementTree.ParseError, UnicodeError, RuntimeError, subprocess.TimeoutExpired) as e:
        raise ValueError('Не удалось извлечь текст. Пришлите исправный DOCX, PDF или TXT в UTF-8.') from e
    return checked(text), note


KINDS = {'brief': 'Техническое задание', 'procedure': 'Регламент', 'exercise': 'Учебное задание',
         'guide': 'Руководство', 'other': 'Другой материал'}
SECTIONS = {'scope': 'Что входит', 'later': 'Отложено или исключено', 'acceptance': 'Как проверить результат',
            'questions': 'Что уточнить до оценки'}


def render(data, document):
    kind = data.get('kind')
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError('Аналитик не определил тип материала. Повторите разбор.')
    source = ' '.join(document.split())
    def items(key):
        value = data.get(key)
        if not isinstance(value, list) or len(value) > 8 or any(not isinstance(v, str) or not v.strip() for v in value):
            raise ValueError('Неполный ответ аналитика. Повторите разбор.')
        return [' '.join(v.split()) for v in value]

    evidence = items('quotes')
    if not evidence or any(q not in source for q in evidence):
        raise ValueError('Цитата аналитика не совпала с исходным текстом. Повторите разбор.')
    result = [KINDS[kind]]
    for key in ('goal', 'readiness'):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError('Аналитик вернул неполный разбор. Повторите запрос.')
    result.append(data['goal'].strip())
    for key, heading in SECTIONS.items():
        values = items(key)
        if values:
            result.append(heading + '\n' + '\n'.join('• ' + v for v in values))
    result.append('Основание в документе\n' + '\n'.join('«' + q + '»' for q in evidence))
    result.append('Готовность к оценке\n' + data['readiness'].strip())
    return '\n\n'.join(result)
