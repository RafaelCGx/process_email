"""
client.py
A very light email client that retrieves information from registration discount form files for automatic processing.

* ----------------------------------------------------------------------------------------------------------------------
* "THE BEER-WARE LICENSE" (Revision 42):
* <rafaelcedenog at gmail dot com> wrote this file. As long as you retain this notice you can do whatever you want with
* this stuff. If we meet some day, and you think this stuff is worth it, you can buy me a beer in return.
* José Rafael Cedeño González
* ----------------------------------------------------------------------------------------------------------------------
"""
import pickle
import os.path
import unicodedata
from pdfminer.pdfparser import PDFParser, PDFSyntaxError
from pdfminer.pdfdocument import PDFDocument
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import base64
from pyzbar.pyzbar import decode
import pandas as pd
from googleapiclient import errors

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pytesseract
from pdf2image import convert_from_bytes, convert_from_path
import sys
import re
import io

from PIL import Image

import skimage.color
import skimage.filters
import skimage.io
import skimage.viewer

import numpy as np

SCOPES = ['https://www.googleapis.com/auth/gmail.compose']

GMAIL_ACCOUNT = 'your_gmail_account@gmail.com'
EMAIL_SUBJECT = 'Re: Orden de aportación institucional'
EMAIL_CONTENT = 'Recibido y enviado a la Tesorería de la Universidad para su trámite.\n' \
                '***Favor de NO responder a este mensaje.***'


def create_creds():
    """
    This function describes the gmail authentication process.
    :return: the representation of the gmail service endpoint
    """
    creds = None
    # The file token.pickle stores the user's access and refresh tokens, and is
    # created automatically when the authorization flow completes for the first
    # time.
    if os.path.exists('token.pickle'):
        with open('token.pickle', 'rb') as token:
            creds = pickle.load(token)
    # If there are no (valid) credentials available, let the user log in.
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)
        # Save the credentials for the next run
        with open('token.pickle', 'wb') as token:
            pickle.dump(creds, token)

    service = build('gmail', 'v1', credentials=creds)
    return service


def check_for_pdf(msg, service):
    """
    This function examines the parts that compose a message looking for the desired pdf file. If the message has
    attached the pdf file the function retrieves the file.
    :param msg: A message to examine
    :param service: the representation of the gmail service endpoint
    :return: the pdf file as bytes
    """
    try:
        for part in msg['payload']['parts']:
            if len(part['filename']) > 0:
                attach_part = service.users().messages().attachments().get(userId='me', messageId=msg['id'],
                                                                           id=part['body']['attachmentId']).execute()
                file_data = base64.urlsafe_b64decode(attach_part['data'])
                parser = PDFParser(io.BytesIO(file_data))
                # doc = PDFDocument(parser)
                file_name = part['filename']
                return file_data, file_name
    except KeyError:
        pass
    except PDFSyntaxError:
        pass
    return None, None


def extract_text_data(string):
    """
    This function extracts the student number and name from a string with the format 'Nombre: <student_number> <name>'
    :param string: A string that contains the student number and name
    :return: The student number and their name
    """
    name = ''
    split_str = string.splitlines()
    split_str = unicodedata.normalize("NFKD", split_str[0])
    split_str = split_str.split(' ')
    try:
        number = split_str[1]
        for np in split_str[2:]:
            if len(np) > 0:
                name += np + ' '
        name = name[:-1]
    except:
        print(string)
        return None, string
    return number, name


def extract_barcode_data(image):
    """
    This function receives the BMP image of a barcode as bytes and decodes the barcode.
    :param item: A BMP image as bytes
    :return: A string with the numeric representation of the barcode
    """
    barcode = None
    try:
        decoded = decode(image)[0]
        barcode = decoded[0].decode("utf-8")
    except:
        pass
    return barcode


def test_account(img):
    account = extract_barcode_data(img)
    if account is None:
        text_account = pytesseract.image_to_string(img)
        s = re.search('8[0-9]{6}', text_account)
        try:
            account = s.group(0)
        except:
            pass
    return account


def method_three(image):
    text = None
    img_gray = image.convert('LA')
    for threshold in [180, 190, 200, 170, 160, 150, 100]:
        im = img_gray.point(lambda p: p > threshold and 255)
        text = pytesseract.image_to_string(im)
        #if 'Nombre' in text and ('Dependencia' or 'Unidad' in text) and '20/21' in text and ('gratuita' or 'Gratuita') in text:
        if len(text) > 800:
            break
    return text


def method_one(image):
    account = None
    img_gray = image.convert('LA')
    for threshold in [180, 190, 200, 170, 160, 150, 100]:
        im = img_gray.point(lambda p: p > threshold and 255)
        account = test_account(im)
        if account is not None:
            # text = text_account
            break
    return account


def method_two(image):
    account = None
    img = np.array(image)
    for sigma in [0.25, 0.5, 1.0, 1.5, 2.0]:
        img = skimage.color.rgb2gray(img)
        blur = skimage.filters.gaussian(img, sigma=sigma)
        t = skimage.filters.threshold_otsu(blur)
        mask = blur > t
        sel = np.zeros_like(img)
        sel[mask] = img[mask]
        img_sel = Image.fromarray(sel)

        account = test_account(img_sel)
        if account is not None:
            break
    return account


def extract_data_with_ocr(image):
    number = None
    account = None
    name = ''
    try:
        text = pytesseract.image_to_string(image)

        if 'Nombre' in text:
            account = extract_barcode_data(image)

            if account is None:
                account = method_one(image)
            if account is None:
                account = method_two(image)
            if len(text) <= 800:
                text = method_three(image)

            # if account is None:
            #     s = re.search('8[0-9]{6}', text)
            #     try:
            #         account = s.group(0)
            #     except:
            #         pass
            # if account is None or len(text) <= 100:
            #     img_gray = image.convert('LA')
            #     for threshold in [180, 190, 200, 170, 160, 150, 100]:
            #         im = img_gray.point(lambda p: p > threshold and 255)
            #         text_account = pytesseract.image_to_string(im)
            #         account = extract_barcode_data(im)
            #         if account is None:
            #             s = re.search('8[0-9]{6}', text_account)
            #             try:
            #                 account = s.group(0)
            #             except:
            #                 pass
            #         if account is not None and 'Nombre' in text_account:
            #             text = text_account
            #             break

            flag_school = False
            flag_cycle = False
            flag_document = False

            if 'Concepto' in text:
                if 'gratuita' in text or 'Gratuita' in text or 'APORTACION':
                    flag_document = True
            if 'Dependencia' in text or 'Unidad' in text:
                if 'Derecho' in text or 'Sociales' in text:
                    flag_school = True
            if 'Ciclo' in text:
                if '21/21' in text:
                    flag_cycle = True

            text = text.splitlines()
            for row in text:
                if 'Nombre' in row:
                    string_split = row.split(' ')
                    number = string_split[1]
                    for n in string_split[2:]:
                        name += n + ' '
                    name = name[:-1]
                    number = number.replace('|', '1')
                    number = number.replace('/', '')
                    number = number.replace(')', 'J')
                    number = number.replace(']', 'J')
                    number = number.replace('%', 'X')
                    number = number[:-1] + number[-1].replace('8', 'B')
                    number = number[:-1] + number[-1].replace('4', 'A')
                    break
        else:
            print(f'FAIL ---- PDF is not a gratuity document')
            return None, None, None
    except:
        e = sys.exc_info()[0]
        print(f"Error: {e}")
        print(f'FAIL ---- PDF could not be read')
        return None, None, None

    if flag_document and flag_school and flag_cycle:
        return name, number, account
    else:
        print(f'FAIL ---- document reading failed {name} {account} {number}')
        return None, None, None


def extract_data(pdf_data):
    """
    This function extracts the required info from the pdf file. It examines the layout of the pdf looking for a text
    container that has the name and student number, and for the figure container that has the image with the account
    number barcode.
    :param pdf_data: the pdf file as bytes
    :return: the account number, the student number, and the name of the student, all strings
    """
    name = None
    number = None
    account = None
    try:
        if type(pdf_data) is not bytes:
            image = convert_from_path(pdf_data, dpi=300)
        else:
            image = convert_from_bytes(pdf_data, dpi=300)
        if len(image) > 0:
            name, number, account = extract_data_with_ocr(image[0])
    except:
        e = sys.exc_info()[0]
        print(f"Error: {e}")
        pass
    return account, number, name


def exists_in_list(number, list):
    if len(list) > 0:
        for e in list:
            if e['Matricula'] == number:
                return True
    return False


def exists_in_dataframe(df, number):
    if df is not None:
        res = df.isin([number]).any().any()
        return res
    return False


def obtain_email(headers):
    for h in headers:
        if h['name'] == 'From':
            return h['value']


def extract_email(text):
    i = None
    for i, t in enumerate(text):
        if t == '<':
            break
    return text[i + 1:-1]


def write_pdf_to_folder(pdf_data, number, email, folder):
    f = None

    if folder == 'failures':
        try:
            os.mkdir(f'{folder}/{email}')
        except FileExistsError:
            pass
        extension = '.pdf'
        if '.pdf' in number:
            extension = ''
        f = open(f"{folder}/{email}/{number}{extension}", "wb")
    else:
        f = open(f"{folder}/{number}.pdf", "wb")
    f.write(pdf_data)
    f.close()


def last_folder_number():
    subfolders = [f.path for f in os.scandir('listados/') if f.is_dir()]
    subfolders.sort()
    last_number = 0
    if len(subfolders) > 0:
        last_subfolder = subfolders[-1]
        last_number = last_subfolder.split('_')[-1]
    return int(last_number)


def load_dataframe(file_name, working_folder=''):
    df = None
    types = None
    if 'listado_gratuidad' in file_name:
        types = {'Cuenta': str, 'Matricula': str, 'Nombre': str, 'Correo': str}
    else:
        types = {'Correo': str, 'Cuenta': str, 'Matricula': str, 'Nombre': str, 'Escuela': str, 'Ciclo 21/21': str}

    if os.path.isfile(working_folder + file_name):
        if '.csv' in file_name:
            df = pd.read_csv(working_folder + file_name, dtype=types)
        else:
            df = pd.read_excel(working_folder + file_name, dtype=types)
        df['Cuenta'] = df['Cuenta']
    return df


def update_working_file(working_file):
    num = int(working_file.split('_')[-1].replace('.xls', ''))
    working_file = 'listado_gratuidad_' + str(num).zfill(3) + '.xls'
    return working_file


def store_data(msg, account, number, name, lst_names, lst_working, num_file, working_folder, pdf_data, email):
    email = extract_email(obtain_email(msg['payload']['headers']))
    print({'Cuenta': account, 'Matricula': number, 'Nombre': name, 'Correo': email})
    lst_names.append({'Cuenta': account, 'Matricula': number, 'Nombre': name, 'Correo': email})
    lst_working.append({'No': num_file, 'Cuenta': account, 'Matricula': number, 'Nombre': name, 'Correo': email})
    write_pdf_to_folder(pdf_data, str(num_file).zfill(3), email, working_folder)


def restart_process(list_number):
    lst_working = []
    list_number += 1
    num_file = 0
    rows_left = 130
    working_folder = 'listados/listado_gratuidad_' + str(list_number).zfill(3)
    try:
        os.mkdir(working_folder)
    except FileExistsError:
        pass
    return lst_working, list_number, num_file, rows_left, working_folder


def store_working_data(lst_working, list_number):
    working_df = pd.DataFrame(lst_working)
    working_file = 'listado_gratuidad_' + str(list_number).zfill(3) + '.xls'
    working_df.to_excel('listados/' + working_file, index=False, columns=['No', 'Cuenta', 'Nombre', 'Matricula'])
    os.system(f'qpdf --empty --pages listados/listado_gratuidad_{str(list_number).zfill(3)}/*.pdf '
              f'-- listados/listado_gratuidad_{str(list_number).zfill(3)}/listado_gratuidad_{str(list_number).zfill(3)}.pdf')


def create_message(sender, to, subject, message_text):
    """Create a message for an email.

    Args:
    sender: Email address of the sender.
    to: Email address of the receiver.
    subject: The subject of the email message.
    message_text: The text of the email message.

    Returns:
    An object containing a base64url encoded email object.
    """
    message = MIMEText(message_text)
    message['to'] = to
    message['from'] = sender
    message['subject'] = subject
    return {'raw': base64.urlsafe_b64encode(message.as_string().encode()).decode()}


def send_message(service, user_id, message):
    """Send an email message.

    Args:
    service: Authorized Gmail API service instance.
    user_id: User's email address. The special value "me"
    can be used to indicate the authenticated user.
    message: Message to be sent.

    Returns:
    Sent Message.
    """
    message = (service.users().messages().send(userId=user_id, body=message)
               .execute())
    print('Message Id: %s' % message['id'])
    return message


def main():
    """
    Main function of the program. This function creates the service and iterates through the messages contained in the
    inbox. If an email contains a pdf file with the expected name, the program extracts the required info and stores it
    in a pandas dataframe to save it as a csv file.
    :return: this function does not return anything.
    """
    lst_names = []
    master_df = load_dataframe('listado_gratuidad.csv')

    lst_working, list_number, num_file, rows_left, working_folder = restart_process(last_folder_number())

    service = create_creds()
    results = service.users().messages().list(userId='me', labelIds=['INBOX']).execute()

    while 'nextPageToken' in results:
        messages = results.get('messages', [])
        for message in messages:
            msg = service.users().messages().get(userId='me', id=message['id']).execute()
            pdf_data, pdf_name = check_for_pdf(msg, service)
            if pdf_data is not None:
                account, number, name = extract_data(pdf_data)
                email = None
                if number is not None and account is not None:
                    if not exists_in_list(number, lst_names) and not exists_in_dataframe(master_df, number):
                        rows_left -= 1
                        num_file += 1
                        store_data(msg, account, number, name, lst_names, lst_working, num_file, working_folder,
                                   pdf_data, email)
                        message = create_message(GMAIL_ACCOUNT, email, EMAIL_SUBJECT, EMAIL_CONTENT)
                        sent = send_message(service, 'me', message)
                        if rows_left == 0:
                            store_working_data(lst_working, list_number)
                            lst_working, list_number, num_file, rows_left, working_folder = restart_process(list_number)
                else:
                    email = extract_email(obtain_email(msg['payload']['headers']))
                    write_pdf_to_folder(pdf_data, pdf_name, email, 'failures')
        page_token = results['nextPageToken']
        results = service.users().messages().list(userId='me', pageToken=page_token, labelIds=['INBOX']).execute()

    store_working_data(lst_working, list_number)

    if master_df is None:
        master_df = pd.DataFrame(lst_names)
        master_df.to_csv('listado_gratuidad.csv', index=False, columns=['Matricula', 'Cuenta', 'Nombre', 'Correo'])
        print(f'Se procesaron {len(master_df)} registros')
    else:
        if len(lst_names) > 0:
            master_df = pd.concat([master_df, pd.DataFrame(lst_names)])
            master_df = master_df.reset_index(drop=True)
            master_df.to_csv('listado_gratuidad.csv', index=False, columns=['Matricula', 'Cuenta', 'Nombre', 'Correo'])
            print(f'Se agregaron {len(lst_names)} registros')
        else:
            print('No hay correos que contengan solicitudes')


if __name__ == '__main__':
    main()
