"""Task timers and seven-day activity totals in the Pi's local timezone."""
import time
from datetime import date, datetime, timedelta

from coco.web.errors import require

SCHEMA = """
CREATE TABLE IF NOT EXISTS task_intervals(
 id INTEGER PRIMARY KEY, child INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 task INTEGER REFERENCES tasks(id) ON DELETE SET NULL, title TEXT NOT NULL, day TEXT NOT NULL,
 started INTEGER NOT NULL, deadline INTEGER NOT NULL, ended INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_timer ON task_intervals(child) WHERE ended IS NULL;
CREATE INDEX IF NOT EXISTS time_by_child_day ON task_intervals(child,day);
"""

def stop(db, child, task=None):
    sql = "UPDATE task_intervals SET ended=max(started,min(?,deadline)) WHERE child=? AND ended IS NULL"
    args = [int(time.time()), child]
    if task is not None:
        sql += " AND task=?"
        args.append(task)
    return db.execute(sql, args).rowcount

def start(db, child, task):
    today = date.today()
    require(task["day"] == today.isoformat() and not task["done"], 409, "Choose an unfinished task for today.")
    current = db.execute("SELECT task FROM task_intervals WHERE child=? AND ended IS NULL",(child,)).fetchone()
    if current and current["task"] == task["id"]:
        return False
    stop(db, child)
    midnight = datetime.combine(today + timedelta(days=1), datetime.min.time())
    db.execute("""INSERT INTO task_intervals(child,task,title,day,started,deadline)
                  VALUES(?,?,?,?,?,?)""",(child,task["id"],task["title"],task["day"],int(time.time()),int(midnight.timestamp())))
    return True

def summary(db, child, last_day):
    last = date.fromisoformat(last_day)
    days = {}
    for back in reversed(range(min(7, last.toordinal()))):
        day = (last - timedelta(days=back)).isoformat()
        days[day] = dict(day=day, seconds=0, chats=0)
    now = int(time.time())
    daily_tasks = {}
    active = None
    for row in db.execute("""SELECT * FROM task_intervals WHERE child=? AND day BETWEEN ? AND ?
                             ORDER BY started,id""", (child,min(days),last_day)):
        end = row["ended"] if row["ended"] is not None else min(now,row["deadline"])
        seconds = max(0,end-row["started"])
        days[row["day"]]["seconds"] += seconds
        if row["day"] == last_day:
            daily_tasks[row["title"]] = daily_tasks.get(row["title"],0) + seconds
            if row["ended"] is None and now < row["deadline"]:
                active = row["task"]
    for row in db.execute("""SELECT day,count(*) AS n FROM events WHERE child=? AND day BETWEEN ? AND ?
                AND detail IN ('Talked with Coco','Sent Coco a message') GROUP BY day""",(child,min(days),last_day)):
        days[row["day"]]["chats"] = row["n"]
    return dict(days=list(days.values()),tasks=daily_tasks,active=active)
