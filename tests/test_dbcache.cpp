// SPDX-License-Identifier: GPL-2.0-only
#include <QCoreApplication>
#include <QDateTime>
#include <QProcess>
#include <QScopeGuard>
#include <QSignalSpy>
#include <QSqlQuery>
#include <QTemporaryDir>
#include <QUuid>
#include <QtTest>

#include "dbcache.h"
#include "test_environment.h"

class DBCacheTest : public QObject {
    Q_OBJECT

    static bool seedDatabase(const QString& filename, const QStringList& statements) {
        const QString name = "seed_" + QUuid::createUuid().toString();
        bool success;
        {
            QSqlDatabase database = QSqlDatabase::addDatabase("QSQLITE", name);
            database.setDatabaseName(filename);
            success = database.open();
            for (const QString& statement : statements) {
                QSqlQuery query(database);
                if (!success || !query.exec(statement)) {
                    success = false;
                    break;
                }
            }
            database.close();
        }
        QSqlDatabase::removeDatabase(name);
        return success;
    }

   private slots:
    void init() {
        QTest::failOnWarning(QRegularExpression(".*"));
        const QString config = qEnvironmentVariable("XDG_CONFIG_HOME");
        QVERIFY(!config.isEmpty());
        QVERIFY(QDir(config).removeRecursively());
        QVERIFY(QDir().mkpath(config));
    }

    void cleanup() {
        QVERIFY2(QSqlDatabase::connectionNames().isEmpty(), qPrintable(QSqlDatabase::connectionNames().join(',')));
    }

    void roundTrip() {
        DBCache cache;
        QVERIFY(cache.init());
        QCOMPARE(cache.get_track_length("missing", "track"), -1);
        const qint64 before = QDateTime::currentSecsSinceEpoch();
        cache.set_track_length("Artist's \"quoted\" name", QString::fromUtf8("海辺"), 217);
        const qint64 after = QDateTime::currentSecsSinceEpoch();
        QCOMPARE(cache.get_track_length("Artist's \"quoted\" name", QString::fromUtf8("海辺")), 217);
        {
            QSqlQuery query(QSqlDatabase::database(QSqlDatabase::connectionNames().first()));
            QVERIFY(query.exec("SELECT timestamp FROM track_length"));
            QVERIFY(query.next());
            const qint64 timestamp = query.value(0).toLongLong();
            QVERIFY(timestamp >= before && timestamp <= after);
            QVERIFY(!query.next());
        }
        QCOMPARE(cache.get_track_length("Other artist", QString::fromUtf8("海辺")), -1);
        cache.set_track_length("Artist's \"quoted\" name", QString::fromUtf8("海辺"), 301);
        QCOMPARE(cache.get_track_length("Artist's \"quoted\" name", QString::fromUtf8("海辺")), 301);
    }

    void simultaneousCaches() {
        DBCache first;
        QVERIFY(first.init());
        first.set_track_length("artist", "title", 180);
        {
            DBCache second;
            QVERIFY(second.init());
            QCOMPARE(second.get_track_length("artist", "title"), 180);
            second.set_track_length("artist", "second", 240);
        }
        QCOMPARE(first.get_track_length("artist", "title"), 180);
        QCOMPARE(first.get_track_length("artist", "second"), 240);
    }

    void releasesConnection() {
        const QStringList before = QSqlDatabase::connectionNames();
        {
            DBCache cache;
            QVERIFY(cache.init());
        }
        QCOMPARE(QSqlDatabase::connectionNames(), before);
    }

    void repeatedInitAndReopen() {
        QTemporaryDir directory;
        const auto clock = [] { return qint64(5000000000); };
        {
            DBCache first(directory.path(), clock);
            QSignalSpy logs(&first, &DBCache::add_log);
            QVERIFY(first.init());
            QCOMPARE(logs.size(), 1);
            QCOMPARE(logs.first().at(0).value<LOG_LEVEL>(), LOG_DEBUG);
            QCOMPARE(logs.first().at(1).toString(), "DB: tables: ");
            first.set_track_length("artist", "title", 450);
            QVERIFY(first.init());
            QCOMPARE(logs.size(), 1);
            QCOMPARE(first.get_track_length("artist", "title"), 450);
        }
        DBCache reopened(directory.path(), clock);
        QSignalSpy logs(&reopened, &DBCache::add_log);
        QVERIFY(reopened.init());
        QCOMPARE(logs.size(), 2);
        QCOMPARE(logs.last().at(0).value<LOG_LEVEL>(), LOG_DEBUG);
        QCOMPARE(logs.last().at(1).toString(), "DB: version: " + QString::number(DB_CURRENT_SCHEMA));
        QCOMPARE(reopened.get_track_length("artist", "title"), 450);
    }

    void emptyClockUsesSystemTime() {
        QTemporaryDir directory;
        DBCache cache(directory.path(), {});
        QVERIFY(cache.init());
        const qint64 before = QDateTime::currentSecsSinceEpoch();
        cache.set_track_length("artist", "title", 180);
        const qint64 after = QDateTime::currentSecsSinceEpoch();
        QCOMPARE(cache.get_track_length("artist", "title"), 180);
        QSqlQuery query(QSqlDatabase::database(QSqlDatabase::connectionNames().first()));
        QVERIFY(query.exec("SELECT timestamp FROM track_length WHERE artist='artist' AND title='title'"));
        QVERIFY(query.next());
        const qint64 timestamp = query.value(0).toLongLong();
        QVERIFY(timestamp >= before && timestamp <= after);
    }

    void expiry_data() {
        QTest::addColumn<qint64>("elapsed");
        QTest::addColumn<int>("expected");
        QTest::newRow("clock-moved-back") << qint64(-1) << 210;
        QTest::newRow("new") << qint64(0) << 210;
        QTest::newRow("before-boundary") << qint64(MAX_TRACK_LENGTH_AGE - 1) << 210;
        QTest::newRow("exact-boundary") << qint64(MAX_TRACK_LENGTH_AGE) << -1;
        QTest::newRow("after-boundary") << qint64(MAX_TRACK_LENGTH_AGE + 1) << -1;
    }

    void expiry() {
        QFETCH(qint64, elapsed);
        QFETCH(int, expected);
        QTemporaryDir directory;
        qint64 now = 5000000000;  // Exercises timestamps beyond a 32-bit epoch.
        DBCache cache(directory.path(), [&now] { return now; });
        QVERIFY(cache.init());
        cache.set_track_length("artist", "title", 210);
        now += elapsed;
        QCOMPARE(cache.get_track_length("artist", "title"), expected);
        cache.set_track_length("artist", "title", 211);
        QCOMPARE(cache.get_track_length("artist", "title"), 211);
    }

    void missingSqliteDriverFailsCleanly() {
        QProcess process;
        process.start(QCoreApplication::applicationFilePath(), {"--without-sqlite"});
        QVERIFY(process.waitForStarted(5000));
        const bool finished = process.waitForFinished(5000);
        if (!finished) {
            process.kill();
            process.waitForFinished(5000);
        }
        QVERIFY(finished);
        QCOMPARE(process.exitStatus(), QProcess::NormalExit);
        QCOMPARE(process.exitCode(), 0);
        QCOMPARE(test_environment::lines(process.readAllStandardOutput()), QByteArray("DB: driver not available\n"));
        QVERIFY2(process.readAllStandardError().isEmpty(), qPrintable(process.errorString()));
    }

    void failedOpenCanBeRetried() {
        QTemporaryDir directory;
        const QString filename = directory.filePath("qtscrob.db");
        QVERIFY(QDir().mkdir(filename));
        DBCache cache(directory.path(), [] { return qint64(42); });
        QVERIFY(!cache.init());
        QVERIFY(QDir().rmdir(filename));
        QVERIFY(cache.init());
        cache.set_track_length("Recovered Artist", "Recovered Track", 246);
        QCOMPARE(cache.get_track_length("Recovered Artist", "Recovered Track"), 246);
    }

    void sqliteLockDoesNotOverwriteExistingCacheEntry() {
        QTemporaryDir directory;
        DBCache cache(directory.path(), [] { return qint64(42); });
        QVERIFY(cache.init());
        cache.set_track_length("artist", "title", 210);
        // Use Qt's public connection registry to bound SQLite's busy handling.
        // Temporary database/query handles are destroyed before cache cleanup.
        {
            QSqlQuery timeout(QSqlDatabase::database(QSqlDatabase::connectionNames().first()));
            QVERIFY(timeout.exec("PRAGMA busy_timeout=1"));
        }
        const QString name = "lock_" + QUuid::createUuid().toString();
        {
            auto lock = QSqlDatabase::addDatabase("QSQLITE", name);
            lock.setDatabaseName(directory.filePath("qtscrob.db"));
            QVERIFY(lock.open());
            QSqlQuery query(lock);
            QVERIFY(query.exec("BEGIN EXCLUSIVE"));
            cache.set_track_length("artist", "title", 999);
            QCOMPARE(cache.get_track_length("artist", "title"), -1);
            QVERIFY(query.exec("ROLLBACK"));
            lock.close();
        }
        QSqlDatabase::removeDatabase(name);
        QCOMPARE(cache.get_track_length("artist", "title"), 210);
        cache.set_track_length("artist", "title", 211);
        QCOMPARE(cache.get_track_length("artist", "title"), 211);
    }

    void parentCannotBeCreated() {
        QTemporaryDir directory;
        const QString parent = directory.filePath("blocking-file");
        QFile file(parent);
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.close();
        DBCache cache(parent + "/child", [] { return qint64(1); });
        QSignalSpy logs(&cache, &DBCache::add_log);
        QVERIFY(!cache.init());
        QCOMPARE(logs.size(), 1);
        QCOMPARE(logs.last().at(0).value<LOG_LEVEL>(), LOG_INFO);
        QCOMPARE(logs.last().at(1).toString(), "DB: path could not be created: " + parent + "/child");
    }

    void readOnlyDatabaseStillAnswersLookups() {
        QTemporaryDir directory;
        const auto clock = [] { return qint64(5000000000); };
        {
            DBCache writable(directory.path(), clock);
            QVERIFY(writable.init());
            writable.set_track_length("artist", "title", 180);
        }
        const QString filename = directory.filePath("qtscrob.db");
        QVERIFY(QFile::setPermissions(filename, QFile::ReadOwner));
        const auto restore =
            qScopeGuard([filename] { QFile::setPermissions(filename, QFile::ReadOwner | QFile::WriteOwner); });
        if (QFile probe(filename); probe.open(QIODevice::ReadWrite)) {
#ifdef Q_OS_LINUX
            // The offline namespace maps this process to root. Repeat the test under ordinary file permissions.
            probe.close();
            QVERIFY(!qEnvironmentVariableIsSet("QTSCROBBLER_TEST_RESTRICTED"));
            QProcess restricted;
            auto environment = QProcessEnvironment::systemEnvironment();
            environment.insert("QTSCROBBLER_TEST_RESTRICTED", "1");
            restricted.setProcessEnvironment(environment);
            restricted.start("setpriv",
                             {"--bounding-set=-dac_override,-dac_read_search", "--inh-caps=-all", "--ambient-caps=-all",
                              "--", QCoreApplication::applicationFilePath(), QTest::currentTestFunction()});
            QVERIFY(restricted.waitForFinished(5000));
            const QByteArray output = restricted.readAllStandardOutput();
            QVERIFY2(restricted.exitStatus() == QProcess::NormalExit && restricted.exitCode() == 0, output.constData());
            return;
#else
            QSKIP("This account can write read-only files, so the database cannot be protected");
#endif
        }
        DBCache cache(directory.path(), clock);
        QVERIFY(cache.init());
        QCOMPARE(cache.get_track_length("artist", "title"), 180);
        cache.set_track_length("artist", "title", 240);
        cache.set_track_length("artist", "new", 240);
        QCOMPARE(cache.get_track_length("artist", "title"), 180);
        QCOMPARE(cache.get_track_length("artist", "new"), -1);
    }

    void databaseCannotOpen() {
        QTemporaryDir directory;
        QVERIFY(QDir().mkpath(directory.filePath("qtscrob.db")));
        DBCache cache(directory.path(), [] { return qint64(1); });
        QSignalSpy logs(&cache, &DBCache::add_log);
        QVERIFY(!cache.init());
        QCOMPARE(logs.size(), 1);
        QCOMPARE(logs.last().at(0).value<LOG_LEVEL>(), LOG_INFO);
        QVERIFY(logs.last().at(1).toString().startsWith("DB: failed to open:"));
    }

    void incompatibleSchema_data() {
        QTest::addColumn<QStringList>("statements");
        QTest::newRow("missing-version") << QStringList{
            "CREATE TABLE schema (name TEXT, value TEXT)",
            "CREATE TABLE track_length (artist TEXT, title TEXT, length INT, timestamp INT)"};
        QTest::newRow("future-version") << QStringList{
            "CREATE TABLE schema (name TEXT, value TEXT)", "INSERT INTO schema VALUES ('version', '99')",
            "CREATE TABLE track_length (artist TEXT, title TEXT, length INT, timestamp INT)"};
        QTest::newRow("missing-track-table")
            << QStringList{"CREATE TABLE schema (name TEXT, value TEXT)", "INSERT INTO schema VALUES ('version', '1')"};
        QTest::newRow("invalid-schema-table")
            << QStringList{"CREATE TABLE schema (other TEXT)",
                           "CREATE TABLE track_length (artist TEXT, title TEXT, length INT, timestamp INT)"};
        QTest::newRow("invalid-track-columns")
            << QStringList{"CREATE TABLE schema (name TEXT, value TEXT)", "INSERT INTO schema VALUES ('version', '1')",
                           "CREATE TABLE track_length (other TEXT)"};
    }

    void incompatibleSchema() {
        QFETCH(QStringList, statements);
        QTemporaryDir directory;
        QVERIFY(seedDatabase(directory.filePath("qtscrob.db"), statements));
        DBCache cache(directory.path(), [] { return qint64(1); });
        QSignalSpy logs(&cache, &DBCache::add_log);
        QVERIFY(!cache.init());
        QVERIFY(!cache.init());  // An open connection alone does not establish a usable cache.
        QVERIFY(logs.last().at(1).toString().startsWith("DB: incompatible cache schema"));
    }

    void schemaCreationFailure_data() {
        QTest::addColumn<QString>("statement");
        QTest::addColumn<QString>("error");
        QTest::newRow("existing-view") << "CREATE VIEW schema AS SELECT 1 AS other"
                                       << "DB: failed to create table schema:";
        QTest::newRow("existing-track-table") << "CREATE TABLE track_length (other TEXT)"
                                              << "DB: failed to create table track_length:";
    }

    void schemaCreationFailure() {
        QFETCH(QString, statement);
        QFETCH(QString, error);
        QTemporaryDir directory;
        QVERIFY(seedDatabase(directory.filePath("qtscrob.db"), {statement}));
        DBCache cache(directory.path(), [] { return qint64(1); });
        QSignalSpy logs(&cache, &DBCache::add_log);
        QVERIFY(!cache.init());
        bool found = false;
        for (const auto& log : logs) found = found || log.at(1).toString().startsWith(error);
        QVERIFY(found);
        QCOMPARE(logs.last().at(1).toString(), "DB: failed to create a new DB");
    }

    void failedCreationRollsBackNewSchemaBeforeRetry() {
        QTemporaryDir directory;
        const QString filename = directory.filePath("qtscrob.db");
        QVERIFY(seedDatabase(filename, {"CREATE TABLE track_length (other TEXT)",
                                        "INSERT INTO track_length VALUES ('pre-existing data')"}));

        DBCache cache(directory.path(), [] { return qint64(42); });
        QVERIFY(!cache.init());

        const QString observerName = "inspect_" + QUuid::createUuid().toString();
        const auto removeObserver = qScopeGuard([&] { QSqlDatabase::removeDatabase(observerName); });
        auto observer = QSqlDatabase::addDatabase("QSQLITE", observerName);
        observer.setDatabaseName(filename);
        QVERIFY(observer.open());
        QVERIFY(!observer.tables().contains("schema"));
        QSqlQuery query(observer);
        QVERIFY(query.exec("SELECT other FROM track_length"));
        QVERIFY(query.next());
        QCOMPARE(query.value(0).toString(), "pre-existing data");
        QVERIFY(!query.next());
        query.finish();

        QVERIFY(query.exec("DROP TABLE track_length"));
        QVERIFY(cache.init());
        cache.set_track_length("Recovered Artist", "Recovered Track", 230);
        QCOMPARE(cache.get_track_length("Recovered Artist", "Recovered Track"), 230);
    }
};

int main(int argc, char** argv) {
    QTemporaryDir home;
    if (!home.isValid()) return 1;
    test_environment::isolate(home.path());
    QCoreApplication application(argc, argv);
    qRegisterMetaType<LOG_LEVEL>();
    if (application.arguments().contains("--without-sqlite")) {
        QCoreApplication::setLibraryPaths({});
        DBCache cache(home.path(), [] { return qint64(1); });
        QSignalSpy logs(&cache, &DBCache::add_log);
        if (cache.init() || logs.size() != 1 || logs[0][1].toString() != "DB: driver not available") return 1;
        QTextStream(stdout) << logs[0][1].toString() << Qt::endl;
        return 0;
    }
    DBCacheTest tests;
    return QTest::qExec(&tests, argc, argv);
}

#include "test_dbcache.moc"
