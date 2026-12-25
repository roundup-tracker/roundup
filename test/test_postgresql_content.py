"""Tests for the storage of FileClass content in a PostgreSQL table"""

import http.client
import io
import os
import shutil
import unittest

from roundup import admin, date
from roundup.backends.blobfiles import FileStorage
from roundup.cgi import client
from roundup.cgi.exceptions import NotModified
from roundup.exceptions import UsageError
from roundup.hyperdb import DatabaseError

from .db_test_base import DBTest, config, makeForm, setupSchema, setupTracker
from .test_postgresql import (
    postgresqlAdditionalDBTest, postgresqlOpener, skip_postgresql)

CHUNK = 1024 * 1024


class ContentOpener(postgresqlOpener):
    """Open a database with the test schema.
    """
    content_classes = 'msg, file'

    def setUp(self):
        shutil.rmtree(config.DATABASE, ignore_errors=True)
        os.makedirs(config.DATABASE + '/files')
        config.RDBMS_CONTENT_CLASSES = self.content_classes
        self.others = []
        self.db = self.open(create=1)

    def tearDown(self):
        config.RDBMS_CONTENT_CLASSES = ''
        for db in self.others:
            db.close()
        self.db.close()
        postgresqlOpener.tearDown(self)
        shutil.rmtree(config.DATABASE, ignore_errors=True)

    def open(self, create=0):
        db = self.module.Database(config, 'admin')
        db.tx_Source = 'cli'
        setupSchema(db, create, self.module)
        return db

    def reopen(self, content_classes):
        self.db.close()
        config.RDBMS_CONTENT_CLASSES = content_classes
        self.db = self.open()

    def rows(self, classname, nodeid):
        self.db.sql('select _offset, octet_length(_data) from __content '
                    'where _class=%s and _itemid=%s order by _offset',
                    (classname, int(nodeid)))
        return self.db.sql_fetchall()

    def path(self, classname, nodeid):
        return FileStorage.filename(self.db, classname, nodeid, create=1)


@skip_postgresql
class postgresqlDBTestContent(ContentOpener, DBTest,
                              postgresqlAdditionalDBTest, unittest.TestCase):
    """Run the generic tests with all content in the database."""
    content_classes = 'msg file file_nidx'

    def setUp(self):
        config.RDBMS_CONTENT_CLASSES = self.content_classes
        DBTest.setUp(self)

    def tearDown(self):
        DBTest.tearDown(self)
        config.RDBMS_CONTENT_CLASSES = ''
        postgresqlOpener.tearDown(self)

    def testUpgrade_8_to_9(self):
        # The downgrade drops the table with the content. So only run it
        # when it is needed by the tests for older versions.
        if hasattr(self, "downgrade_only"):
            postgresqlAdditionalDBTest.testUpgrade_8_to_9(self)

    def testDestroyBlob(self):
        f1 = self.db.file.create(content='hello', type="text/plain")
        self.db.commit()
        self.assertEqual(self.rows('file', f1), [(0, 5)])
        self.db.file.destroy(f1)
        self.db.commit()
        self.assertEqual(self.rows('file', f1), [])


@skip_postgresql
class postgresqlContentTest(ContentOpener, unittest.TestCase):

    def test_roundtrip(self):
        for content in (b'', b'x', b'\x00\xff\r\n', 'Grüße'.encode('utf-8'),
                        b'a' * CHUNK, os.urandom(2 * CHUNK + 17)):
            nodeid = self.db.file.create(content=content, type='x/y')
            self.db.commit()
            self.assertEqual(self.db.file.get(nodeid, 'binary_content'),
                             content)
            self.assertEqual(self.db.filesize('file', nodeid), len(content))
            self.assertFalse(os.path.exists(self.path('file', nodeid)))
        self.assertEqual([o for o, n in self.rows('file', nodeid)],
                         [0, CHUNK, 2 * CHUNK])

    def test_replace_and_rollback(self):
        nodeid = self.db.file.create(content=b'a' * (CHUNK + 1))
        self.db.commit()
        self.db.file.set(nodeid, content='short')
        self.assertEqual(self.db.file.get(nodeid, 'content'), 'short')
        self.db.rollback()
        self.assertEqual(self.db.filesize('file', nodeid), CHUNK + 1)
        self.db.file.set(nodeid, content='short')
        self.db.commit()
        self.assertEqual(self.rows('file', nodeid), [(0, 5)])

    def test_atomic_commit(self):
        """There is no step after the SQL commit that could get lost"""
        nodeid = self.db.msg.create(content='old')
        self.db.commit()
        self.db.msg.set(nodeid, content='new')
        self.db.sql_commit()
        other = self.open()
        self.others.append(other)
        self.assertEqual(other.msg.get(nodeid, 'content'), 'new')

    def test_reader_sees_one_version(self):
        nodeid = self.db.file.create(content=b'a' * (3 * CHUNK))
        self.db.commit()
        other = self.open()
        self.others.append(other)
        chunks = other.iter_content('file', nodeid)
        seen = [next(chunks)]
        self.db.file.set(nodeid, content=b'b' * (3 * CHUNK))
        self.db.commit()
        seen.extend(chunks)
        self.assertEqual(set(b''.join(seen)), {ord('a')})

    def test_range(self):
        content = os.urandom(2 * CHUNK + 10)
        nodeid = self.db.file.create(content=content)
        for start, length in ((0, 1), (5, 10), (CHUNK - 1, 2), (CHUNK, 1),
                              (CHUNK + 5, CHUNK + 5), (0, len(content))):
            self.assertEqual(
                b''.join(self.db.iter_content('file', nodeid, start, length)),
                content[start:start + length])

    def test_missing_content(self):
        nodeid = self.db.msg.create(content='x')
        self.db.sql('delete from __content')
        self.assertIn('ERROR reading file', self.db.msg.get(nodeid, 'content'))
        # the transaction is still usable
        self.assertEqual(self.db.msg.get(nodeid, 'id'), nodeid)

    def test_wrong_option(self):
        self.db.close()
        for name in ('nosuchclass', 'issue'):
            config.RDBMS_CONTENT_CLASSES = name
            db = self.module.Database(config, 'admin')
            self.others.append(db)
            with self.assertRaises(DatabaseError) as cm:
                setupSchema(db, 0, self.module)
            self.assertIn(name, str(cm.exception))
        config.RDBMS_CONTENT_CLASSES = ''
        self.db = self.open()

    def test_switching_never_shows_old_content(self):
        self.reopen('')
        nodeid = self.db.msg.create(content='file 1')
        self.db.commit()
        self.assertTrue(os.path.exists(self.path('msg', nodeid)))

        self.reopen('msg')
        self.assertEqual(self.db.msg.get(nodeid, 'content'), 'file 1')
        self.db.msg.set(nodeid, content='database')
        self.db.commit()
        with self.assertRaises(IOError):
            self.db.filename('msg', nodeid)

        # option is off, but the content is newer than the file
        self.reopen('')
        self.assertEqual(self.db.msg.get(nodeid, 'content'), 'database')
        self.db.msg.set(nodeid, content='file 2')
        self.assertEqual(self.db.msg.get(nodeid, 'content'), 'file 2')
        self.db.rollback()
        self.assertEqual(self.db.msg.get(nodeid, 'content'), 'database')
        self.db.msg.set(nodeid, content='file 2')
        self.db.commit()
        self.assertEqual(self.rows('msg', nodeid), [])
        self.assertEqual(self.db.msg.get(nodeid, 'content'), 'file 2')

    def test_destroy_removes_old_file(self):
        self.reopen('')
        nodeid = self.db.msg.create(content='x')
        self.db.commit()
        self.reopen('msg')
        self.movecontent('msg', 'database')
        self.assertTrue(os.path.exists(self.path('msg', nodeid)))
        self.db.msg.destroy(nodeid)
        self.db.commit()
        self.assertFalse(os.path.exists(self.path('msg', nodeid)))
        self.assertEqual(self.rows('msg', nodeid), [])

    def movecontent(self, *args):
        tool = admin.AdminTool()
        tool.db = self.db
        tool.verbose = False
        return tool.do_movecontent(list(args))

    def test_movecontent(self):
        self.reopen('')
        big = os.urandom(CHUNK + 3)
        msg = self.db.msg.create(content='Grüße')
        changed = self.db.msg.create(content='old')
        retired = self.db.msg.create(content='retired')
        self.db.msg.retire(retired)
        att = self.db.file.create(content=big, type='x/y')
        self.db.commit()

        with self.assertRaises(UsageError):   # option is not set
            self.movecontent('msg', 'database')
        self.reopen('msg,file')
        for args in (['msg'], ['msg', 'nowhere'], ['issue', 'database'],
                     ['msg', 'filesystem']):
            with self.assertRaises(UsageError):
                self.movecontent(*args)

        self.db.msg.set(changed, content='new')
        self.db.commit()
        # do it twice, the second run has nothing to do
        for _i in range(2):
            self.assertEqual(self.movecontent('msg,file', 'database'), 0)
            self.assertEqual(self.db.msg.get(msg, 'content'), 'Grüße')
            self.assertEqual(self.db.msg.get(changed, 'content'), 'new')
            self.assertEqual(self.db.msg.get(retired, 'content'), 'retired')
            self.assertEqual(self.db.file.get(att, 'binary_content'), big)
        self.assertEqual(len(self.rows('file', att)), 2)

        self.assertTrue(os.path.exists(self.path('msg', msg)))
        self.assertEqual(self.movecontent('msg,file', 'cleanup'), 0)
        self.assertEqual(FileStorage.numfiles(self.db), 0)
        self.assertEqual(self.db.msg.get(msg, 'content'), 'Grüße')

        self.reopen('')
        self.assertEqual(self.movecontent('msg,file', 'filesystem'), 0)
        self.db.sql('select count(*) from __content')
        self.assertEqual(self.db.sql_fetchone()[0], 0)
        self.assertEqual(FileStorage.numfiles(self.db), 4)
        self.assertEqual(self.db.msg.get(changed, 'content'), 'new')
        self.assertEqual(self.db.file.get(att, 'binary_content'), big)

    def test_movecontent_missing_file(self):
        self.reopen('')
        lost = self.db.msg.create(content='lost')
        good = self.db.msg.create(content='good')
        self.db.commit()
        os.remove(self.path('msg', lost))
        self.reopen('msg')
        # reported, but the other items are moved
        self.assertEqual(self.movecontent('msg', 'database'), 1)
        self.assertEqual(self.rows('msg', good), [(0, 4)])

    def test_movecontent_keeps_uncommitted_changes(self):
        tool = admin.AdminTool()
        tool.db = self.db
        tool.db_uncommitted = True
        with self.assertRaises(UsageError):
            tool.do_movecontent(['msg', 'database'])


class Request:
    """Collect the response"""
    def __init__(self, headers):
        self.headers = http.client.HTTPMessage()
        for name, value in headers.items():
            self.headers[name] = value
        self.wfile = io.BytesIO()
        self.sent = {}

    def start_response(self, headers, response):
        self.sent = dict(headers)
        self.status = response


@skip_postgresql
class postgresqlServeContentTest(unittest.TestCase):
    dirname = '_test_serve_content'

    def setUp(self):
        config.RDBMS_CONTENT_CLASSES = 'msg, file'
        self.instance = setupTracker(self.dirname, 'postgresql')
        self.db = self.instance.open('admin')
        self.db.tx_Source = 'web'

    def tearDown(self):
        config.RDBMS_CONTENT_CLASSES = ''
        self.db.close()
        self.instance.nuke()
        shutil.rmtree(self.dirname, ignore_errors=True)

    def serve(self, designator, method='GET', **headers):
        headers = {k.replace('_', '-'): v for k, v in headers.items()}
        env = {'PATH_INFO': designator, 'REQUEST_METHOD': method}
        if 'Range' in headers:
            env['HTTP_RANGE'] = headers['Range']
        request = Request(headers)
        cl = client.Client(self.instance, request, env, makeForm({}))
        cl.db = self.db
        cl.userid = '1'
        cl.serve_file(designator)
        return request

    def test_text(self):
        # Content-Length has to count bytes, not characters
        content = 'Grüße aus Österreich'
        msg = self.db.msg.create(content=content, author='1',
                                 date=date.Date())
        self.db.commit()
        r = self.serve('msg' + msg)
        self.assertEqual(r.wfile.getvalue(), content.encode('utf-8'))
        self.assertEqual(int(r.sent['Content-Length']),
                         len(content.encode('utf-8')))

    def test_binary(self):
        for size in (300, 2 * CHUNK + 5):
            content = os.urandom(size)
            nodeid = self.db.file.create(content=content, name='x',
                                         type='application/pdf')
            self.db.commit()
            designator = 'file' + nodeid
            r = self.serve(designator)
            self.assertEqual(r.wfile.getvalue(), content)
            self.assertEqual(r.sent['Content-Length'], str(size))
            etag = r.sent['ETag']

            r = self.serve(designator, method='HEAD')
            self.assertEqual(r.wfile.getvalue(), b'')

            r = self.serve(designator, Range='bytes=100-199')
            self.assertEqual(r.status, 206)
            self.assertEqual(r.wfile.getvalue(), content[100:200])

            r = self.serve(designator, Range='bytes=0-%d' % size)
            self.assertEqual(r.status, 416)

            with self.assertRaises(NotModified):
                self.serve(designator, If_None_Match=etag)
            self.db.file.set(nodeid, content=os.urandom(size))
            self.db.commit()
            # same size, but other content
            self.assertNotEqual(
                self.serve(designator, If_None_Match=etag).sent['ETag'], etag)

    def test_compressed(self):
        nodeid = self.db.file.create(content=b'text ' * 1000, name='x',
                                     type='text/plain')
        self.db.commit()
        r = self.serve('file' + nodeid, Accept_Encoding='gzip')
        self.assertEqual(r.sent['Content-Encoding'], 'gzip')
        self.assertEqual(int(r.sent['Content-Length']),
                         len(r.wfile.getvalue()))
        with self.assertRaises(NotModified):
            self.serve('file' + nodeid, If_None_Match=r.sent['ETag'])
