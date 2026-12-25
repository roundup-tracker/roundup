"""Store the content of FileClass items in a PostgreSQL table.

The content is split into chunks, so that a large attachment can be
written and served without needing several times its size in memory.
All changes are part of the current database transaction.  This means
the content is committed (or rolled back) with the other properties.

The classes named in the config option [rdbms] content_classes write to
the table, all others write to the file system.  Reading does not depend
on the option: content in the table is always preferred, content that
is not in the table is read from the file system.  So a tracker can
change the option at any time and move existing content later using
"roundup-admin movecontent".
"""
__docformat__ = 'restructuredtext'

import os

import psycopg2

from roundup import hyperdb
from roundup.anypy.strings import bs2b
from roundup.backends.blobfiles import FileStorage
from roundup.i18n import _


class DatabaseContentStorage(FileStorage):
    """Mixin for the PostgreSQL Database class. Must precede the
       rdbms_common Database in the list of base classes.
    """

    # Only used when writing. Reading works with chunks of any size.
    content_chunk_size = 1024 * 1024

    def create_content_table(self):
        self.sql('CREATE TABLE __content (_class VARCHAR(255) NOT NULL, '
                 '_itemid INTEGER NOT NULL, _offset BIGINT NOT NULL, '
                 '_data BYTEA NOT NULL, '
                 'PRIMARY KEY (_class, _itemid, _offset))')

    def content_classes(self):
        """Names of the classes that write content to the database."""
        return self.config.RDBMS_CONTENT_CLASSES.replace(',', ' ').split()

    def check_content_classes(self):
        for classname in self.content_classes():
            if not isinstance(self.classes.get(classname), hyperdb.FileClass):
                raise hyperdb.DatabaseError(_(
                    'Config option content_classes in section rdbms: '
                    '"%s" is not a FileClass of this tracker.') % classname)

    def content_info(self, classname, nodeid):
        """Return (size, version) of content stored in the database.

        Return None if the database has no content for the item. The
        version changes when the content is replaced.
        """
        self.sql('select sum(octet_length(_data)), min(xmin::text) '
                 'from __content where _class=%s and _itemid=%s',
                 (classname, int(nodeid)))
        size, version = self.sql_fetchone()
        if size is None:
            return None
        return int(size), version

    def iter_content(self, classname, nodeid, offset=0, length=None):
        """Generate the content in the database chunk by chunk.

        A server side cursor is used, so only one chunk is in memory and
        all chunks belong to the same version of the content.
        """
        sql = ('select _offset, _data from __content '
               'where _class=%s and _itemid=%s '
               'and _offset + octet_length(_data) >= %s')
        args = [classname, int(nodeid), offset]
        end = None
        if length is not None:
            end = offset + length
            sql += ' and _offset < %s'
            args.append(end)
        cursor = self.conn.cursor(name='roundup_content')
        try:
            cursor.itersize = 1
            cursor.execute(sql + ' order by _offset', args)
            for start, data in cursor:
                stop = None if end is None else end - start
                yield bytes(data[max(offset - start, 0):stop])
        finally:
            cursor.close()

    def store_content(self, classname, nodeid, chunks):
        """Replace the content in the database by the given chunks."""
        self._delete_content(classname, nodeid)
        offset = 0
        for chunk in chunks:
            # content without any data needs a row too
            if not chunk and offset:
                continue
            self.sql('insert into __content (_class, _itemid, _offset, _data)'
                     ' values (%s, %s, %s, %s)',
                     (classname, int(nodeid), offset, psycopg2.Binary(chunk)))
            offset += len(chunk)

    def lock_content(self, classname, nodeid):
        """Serialize changes of the content of an item."""
        self.sql('select id from _%s where id=%%s for update' % classname,
                 (int(nodeid),))
        self.sql_fetchone()

    def _delete_content(self, classname, nodeid):
        self.lock_content(classname, nodeid)
        self.sql('delete from __content where _class=%s and _itemid=%s',
                 (classname, int(nodeid)))

    def _split(self, content):
        view = memoryview(content)
        for start in range(0, max(len(view), 1), self.content_chunk_size):
            yield view[start:start + self.content_chunk_size]

    def _read_chunks(self, path):
        with open(path, 'rb') as f:
            chunk = f.read(self.content_chunk_size)
            yield chunk
            while chunk:
                chunk = f.read(self.content_chunk_size)
                yield chunk

    #
    # FileStorage interface
    #
    def storefile(self, classname, nodeid, property_, content):
        if classname in self.content_classes():
            self.store_content(classname, nodeid, self._split(bs2b(content)))
            return
        # content in the database would hide the new file
        self._delete_content(classname, nodeid)
        FileStorage.storefile(self, classname, nodeid, property_, content)

    def getfile(self, classname, nodeid, property_):
        # Most content is a single chunk, get that with a single query.
        self.sql('select _data from __content where _class=%s and '
                 '_itemid=%s order by _offset limit 2',
                 (classname, int(nodeid)))
        rows = self.sql_fetchall()
        if len(rows) == 1:
            return bytes(rows[0][0])
        if rows:
            return b''.join(self.iter_content(classname, nodeid))
        return FileStorage.getfile(self, classname, nodeid, property_)

    def filesize(self, classname, nodeid, property_=None, create=0):
        info = self.content_info(classname, nodeid)
        if info:
            return info[0]
        return FileStorage.filesize(self, classname, nodeid, property_, create)

    def filename(self, classname, nodeid, property_=None, create=0):
        if not create and self.content_info(classname, nodeid):
            # an outdated file may exist, don't hand it out
            raise IOError('content of %s%s is stored in the database' % (
                classname, nodeid))
        return FileStorage.filename(self, classname, nodeid, property_, create)

    def export_content(self, classname, nodeid, dest):
        if not self.content_info(classname, nodeid):
            FileStorage.export_content(self, classname, nodeid, dest)
            return
        with open(dest, 'wb') as f:
            for chunk in self.iter_content(classname, nodeid):
                f.write(chunk)

    def import_content(self, classname, nodeid, source):
        if classname in self.content_classes():
            self.store_content(classname, nodeid, self._read_chunks(source))
            return
        self._delete_content(classname, nodeid)
        FileStorage.import_content(self, classname, nodeid, source)

    def rollbackStoreFile(self, classname, nodeid, property_, **databases):
        # The rollback may have restored content in the database, so
        # self.filename() can't be used to find the temporary file.
        os.remove(self._tempfile(FileStorage.filename(
            self, classname, nodeid, property_, create=1)))

    def numfiles(self):
        self.sql('select count(*) from __content where _offset=0')
        return self.sql_fetchone()[0] + FileStorage.numfiles(self)

    #
    # Moving existing content, used by roundup-admin. Each method
    # handles one item, commits, and returns True if there was
    # something to do.
    #
    def _same_content(self, classname, nodeid, path):
        with open(path, 'rb') as f:
            for chunk in self.iter_content(classname, nodeid):
                if f.read(len(chunk)) != chunk:
                    return False
            return not f.read(1)

    def move_content_to_database(self, classname, nodeid):
        """Copy a file to the database. The file is not removed."""
        self.lock_content(classname, nodeid)
        if self.content_info(classname, nodeid):
            self.rollback()
            return False
        path = FileStorage.filename(self, classname, nodeid)
        self.store_content(classname, nodeid, self._read_chunks(path))
        if not self._same_content(classname, nodeid, path):
            self.rollback()
            raise IOError('verification of %s%s failed' % (classname, nodeid))
        self.commit()
        return True

    def move_content_to_filesystem(self, classname, nodeid):
        """Write content to its file, then remove it from the database."""
        self.lock_content(classname, nodeid)
        if not self.content_info(classname, nodeid):
            self.rollback()
            return False
        path = FileStorage.filename(self, classname, nodeid, create=1)
        os.umask(self.umask)
        if not os.path.exists(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        # The database is preferred until the commit, so the file can be
        # put in place first and a crash does not lose anything.
        temp = path + '.move'
        with open(temp, 'wb') as f:
            for chunk in self.iter_content(classname, nodeid):
                f.write(chunk)
            f.flush()
            os.fsync(f.fileno())
        if not self._same_content(classname, nodeid, temp):
            self.rollback()
            os.remove(temp)
            raise IOError('verification of %s%s failed' % (classname, nodeid))
        os.replace(temp, path)
        self._delete_content(classname, nodeid)
        self.commit()
        return True

    def remove_migrated_file(self, classname, nodeid):
        """Remove the file of an item whose content is in the database."""
        self.lock_content(classname, nodeid)
        found = False
        if self.content_info(classname, nodeid):
            try:
                os.remove(FileStorage.filename(self, classname, nodeid))
                found = True
            except IOError:
                pass  # there is no file
        self.rollback()
        return found

    #
    # hooks into the RDBMS backend
    #
    def post_init(self):
        super(DatabaseContentStorage, self).post_init()
        self.check_content_classes()

    def destroynode(self, classname, nodeid):
        super(DatabaseContentStorage, self).destroynode(classname, nodeid)
        self.sql('delete from __content where _class=%s and _itemid=%s',
                 (classname, int(nodeid)))

    def drop_class(self, cn, spec):
        super(DatabaseContentStorage, self).drop_class(cn, spec)
        self.sql('delete from __content where _class=%s', (cn,))

    def clear(self):
        super(DatabaseContentStorage, self).clear()
        self.sql('delete from __content')
