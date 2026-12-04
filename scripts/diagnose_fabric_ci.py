"""Bounded, read-only CI connection diagnostic. Never prints tokens or rows."""
import base64
import json
import logging
import os
import re
import struct
import subprocess
import urllib.error
import urllib.request
import uuid

SERVER = 'o7sfync5sacejjso37mcul4th4-h66crwwejjwepj4pmler6mi6ti.datawarehouse.fabric.microsoft.com'
WORKSPACE = 'da28bc3f-4ac4-476c-a78f-62c91f311e9a'
ENDPOINT = '3649e154-3377-422e-b674-662dd915de96'
LAKEHOUSE = 'a03b0c0d-9905-4bc5-a33a-8a07c55465ba'
APP = '0fd7ee30-a973-484f-9259-e068e08727f7'
OBJECT = 'ed771410-e2b0-46da-a0ed-551f2edb8cbc'
TENANT = '345ce477-905d-4404-a64e-dfd82a2f933f'
TABLES = ('dbo.inclusion_concerns', 'dbo.inclusion_concern_actions',
          'dbo.inclusion_application_barriers', 'dbo.learning_plan_version',
          'dbo.learning_apprentice_version',
          'staging_dv17.learning_onboarding_application_version')


def emit(test, **fields):
    print(json.dumps(dict(test=test, **fields)), flush=True)


def claims(token):
    payload = token.split('.')[1]
    value = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
    # Only fixed, non-secret identity checks reach the public workflow log.
    return dict(app_matches=(value.get('appid') or value.get('azp')) == APP,
                object_matches=value.get('oid') == OBJECT,
                tenant_matches=value.get('tid') == TENANT,
                sql_audience_matches=value.get('aud', '').rstrip('/') == 'https://database.windows.net')


def safe_error(error):
    args = getattr(error, 'args', ())
    state = args[0] if args and args[0] in ('28000','08001','08S01','HYT00','HYT01','42000','42S02','HY000') else 'other'
    raw = ' '.join(str(a) for a in args)
    allowed = {18456,4060,229,208,53,10060,11001}
    codes = sorted({int(c) for c in re.findall(r'\((\d{1,6})\)', raw)} & allowed)
    return dict(sqlstate=state, native_codes=codes,
                database_unavailable_signal='database was not found' in raw.lower())


def api_get(path, token):
    req = urllib.request.Request('https://api.fabric.microsoft.com/v1/' + path,
                                 headers={'Authorization': 'Bearer ' + token})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, None
    except Exception:
        return 'transport_failed', None


def main():
    import pyodbc
    from azure.identity import DefaultAzureCredential, AzureCliCredential
    logging.disable(logging.CRITICAL)
    pyodbc.pooling = False
    emit('safety', business_writes=False, permissions_changed=False, business_rows_logged=False)
    default = DefaultAzureCredential()
    token = default.get_token('https://database.windows.net/.default').token
    emit('sync_credential_identity', **claims(token))
    cli = AzureCliCredential()
    cli_token = cli.get_token('https://database.windows.net/.default').token
    emit('explicit_cli_identity', **claims(cli_token))
    fabric_token = cli.get_token('https://api.fabric.microsoft.com/.default').token
    for kind, item in [('endpoint', ENDPOINT), ('lakehouse', LAKEHOUSE)]:
        status, item_data = api_get(f'workspaces/{WORKSPACE}/items/{item}', fabric_token)
        emit('fabric_item_' + kind, http_status=status,
             expected_item=(item_data or {}).get('id') == item)
    status, lakehouse = api_get(f'workspaces/{WORKSPACE}/lakehouses/{LAKEHOUSE}', fabric_token)
    remote = ((lakehouse or {}).get('properties') or {}).get('sqlEndpointProperties') or {}
    emit('server_metadata', http_status=status,
         server_matches=remote.get('connectionString') == SERVER,
         endpoint_matches=remote.get('id') == ENDPOINT)
    packed_bytes = token.encode('utf-16-le')
    packed = struct.pack('<I',len(packed_bytes)) + packed_bytes
    # Bounded comparison: exact sync catalog, immutable endpoint ID, then master.
    for label, catalog in [('sync_name','s4g_silver'), ('endpoint_id',ENDPOINT), ('master','master')]:
        try:
            conn = pyodbc.connect('DRIVER={ODBC Driver 18 for SQL Server};'
                f'Server=tcp:{SERVER},1433;Database={catalog};Encrypt=yes;TrustServerCertificate=no;',
                attrs_before={1256:packed}, autocommit=True, timeout=20)
        except pyodbc.Error as error:
            emit('sql_connect_' + label, succeeded=False, **safe_error(error))
            continue
        conn.timeout = 20
        emit('sql_connect_' + label, succeeded=True)
        try:
            if label == 'master':
                continue
            cur = conn.cursor()
            cur.execute('SELECT DB_NAME()')
            emit('catalog_' + label, is_silver=cur.fetchone()[0] == 's4g_silver')
            for table in TABLES:
                try:
                    # Compile SELECT permissions without returning a single business row.
                    cur.execute('SELECT TOP (0) * FROM ' + table)
                    cur.fetchall()
                    emit('table_' + label, table=table, select_allowed=True)
                except pyodbc.Error as error:
                    emit('table_' + label, table=table, select_allowed=False, **safe_error(error))
        finally:
            conn.close()
    default.close()
    cli.close()
    emit('complete', business_writes=False)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # Azure/HTTP exceptions can contain tokens or server data. Never print them.
        emit('diagnostic_setup', succeeded=False)
        raise SystemExit(1)
