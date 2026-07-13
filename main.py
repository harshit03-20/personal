import os
import datetime
import base64
from fastapi import FastAPI, Request, Form, Depends, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

import models
import database
from database import engine, get_db

# Create the SQLite tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="AetherOS Monolith")

# Mount static assets
app.mount("/static", StaticFiles(directory="static"), name="static")

# Templates setup
templates = Jinja2Templates(directory="templates")

# Obfuscation utilities for Password Vault
def encrypt_password(password: str) -> str:
    return base64.b64encode(password.encode()).decode()

def decrypt_password(encoded: str) -> str:
    try:
        return base64.b64decode(encoded.encode()).decode()
    except Exception:
        return "Decryption Error"

# --- PAGE ROUTERS & RENDER HELPERS ---

@app.get("/", response_class=HTMLResponse)
def get_dashboard(request: Request, db: Session = Depends(get_db)):
    # 1. System Statistics
    pending_tasks = db.query(models.Task).filter(models.Task.status != "Done").count()
    
    today = datetime.date.today()
    today_finances = db.query(models.Finance).filter(models.Finance.date == today, models.Finance.type == "Expense").all()
    today_expenses = sum(f.amount for f in today_finances)
    
    total_habits = db.query(models.Habit).count()
    completed_habits = db.query(models.HabitLog).filter(models.HabitLog.date == today, models.HabitLog.completed == True).count()
    
    vault_items = db.query(models.VaultItem).count()
    
    stats = {
        "pending_tasks": pending_tasks,
        "today_expenses": today_expenses,
        "total_habits": total_habits,
        "completed_habits": completed_habits,
        "vault_items": vault_items
    }
    
    # 2. Active Tasks
    active_tasks = db.query(models.Task).filter(models.Task.status != "Done").order_by(models.Task.due_date.asc()).limit(5).all()
    
    # 3. Latest Note Snapshot
    latest_note = db.query(models.Note).order_by(models.Note.updated_at.desc()).first()
    
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "active_page": "dashboard",
            "stats": stats,
            "active_tasks": active_tasks,
            "latest_note": latest_note
        }
    )

# --- 1. TASKS ROUTERS (KANBAN) ---

def render_kanban_board(request: Request, db: Session):
    tasks_todo = db.query(models.Task).filter(models.Task.status == "Todo").all()
    tasks_in_progress = db.query(models.Task).filter(models.Task.status == "In Progress").all()
    tasks_done = db.query(models.Task).filter(models.Task.status == "Done").all()
    return templates.TemplateResponse(
        "tasks.html",
        {
            "request": request,
            "active_page": "tasks",
            "tasks_todo": tasks_todo,
            "tasks_in_progress": tasks_in_progress,
            "tasks_done": tasks_done
        }
    )

@app.get("/tasks", response_class=HTMLResponse)
def get_tasks_page(request: Request, db: Session = Depends(get_db)):
    return render_kanban_board(request, db)

@app.post("/tasks/add")
def add_task(
    request: Request,
    title: str = Form(...),
    description: str = Form(None),
    priority: str = Form("Medium"),
    status: str = Form("Todo"),
    due_date: str = Form(None),
    db: Session = Depends(get_db)
):
    parsed_date = None
    if due_date:
        try:
            parsed_date = datetime.datetime.strptime(due_date, "%Y-%m-%d").date()
        except ValueError:
            pass
            
    new_task = models.Task(
        title=title,
        description=description,
        priority=priority,
        status=status,
        due_date=parsed_date
    )
    db.add(new_task)
    db.commit()
    
    # If HTMX request, return the updated kanban board partial (we extract the board block using custom selector or re-render)
    # Re-rendering the whole page is easiest, and HTMX swaps #kanban-board selector automatically
    return render_kanban_board(request, db)

@app.post("/tasks/{task_id}/status")
def update_task_status(
    request: Request,
    task_id: int,
    status: str,
    db: Session = Depends(get_db)
):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if task:
        task.status = status
        db.commit()
    return render_kanban_board(request, db)

@app.delete("/tasks/{task_id}")
def delete_task(request: Request, task_id: int, db: Session = Depends(get_db)):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if task:
        db.delete(task)
        db.commit()
    return render_kanban_board(request, db)


# --- 2. NOTES ROUTERS ---

def render_notes_grid(request: Request, db: Session, notes=None):
    if notes is None:
        notes = db.query(models.Note).order_by(models.Note.updated_at.desc()).all()
    return templates.TemplateResponse(
        "notes.html",
        {
            "request": request,
            "active_page": "notes",
            "notes": notes
        }
    )

@app.get("/notes", response_class=HTMLResponse)
def get_notes_page(request: Request, db: Session = Depends(get_db)):
    return render_notes_grid(request, db)

@app.post("/notes/add")
def add_note(
    request: Request,
    title: str = Form(...),
    content: str = Form(None),
    tags: str = Form(None),
    db: Session = Depends(get_db)
):
    new_note = models.Note(title=title, content=content, tags=tags)
    db.add(new_note)
    db.commit()
    return render_notes_grid(request, db)

@app.get("/notes/search")
def search_notes(request: Request, q: str = "", db: Session = Depends(get_db)):
    if q:
        notes = db.query(models.Note).filter(
            models.Note.title.contains(q) | 
            models.Note.content.contains(q) | 
            models.Note.tags.contains(q)
        ).order_by(models.Note.updated_at.desc()).all()
    else:
        notes = db.query(models.Note).order_by(models.Note.updated_at.desc()).all()
    return render_notes_grid(request, db, notes=notes)

@app.delete("/notes/{note_id}")
def delete_note(request: Request, note_id: int, db: Session = Depends(get_db)):
    note = db.query(models.Note).filter(models.Note.id == note_id).first()
    if note:
        db.delete(note)
        db.commit()
    return render_notes_grid(request, db)


# --- 3. FINANCE ROUTERS ---

def get_finance_summary(db: Session):
    transactions = db.query(models.Finance).all()
    total_income = sum(t.amount for t in transactions if t.type == "Income")
    total_expense = sum(t.amount for t in transactions if t.type == "Expense")
    net_balance = total_income - total_expense
    return {
        "total_income": total_income,
        "total_expense": total_expense,
        "net_balance": net_balance
    }

def render_finance_ledger(request: Request, db: Session):
    transactions = db.query(models.Finance).order_by(models.Finance.date.desc(), models.Finance.created_at.desc()).all()
    summary = get_finance_summary(db)
    
    # We render the full page, HTMX will select and swap what it needs
    return templates.TemplateResponse(
        "finance.html",
        {
            "request": request,
            "active_page": "finance",
            "transactions": transactions,
            "summary": summary
        }
    )

@app.get("/finance", response_class=HTMLResponse)
def get_finance_page(request: Request, db: Session = Depends(get_db)):
    return render_finance_ledger(request, db)

@app.post("/finance/add")
def add_transaction(
    request: Request,
    type: str = Form(...),
    amount: float = Form(...),
    category: str = Form(...),
    description: str = Form(None),
    date: str = Form(...),
    db: Session = Depends(get_db)
):
    parsed_date = datetime.date.today()
    if date:
        try:
            parsed_date = datetime.datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            pass
            
    new_tx = models.Finance(
        type=type,
        amount=amount,
        category=category,
        description=description,
        date=parsed_date
    )
    db.add(new_tx)
    db.commit()
    return render_finance_ledger(request, db)

@app.post("/finance/quick-add")
def quick_add_expense(
    amount: float = Form(...),
    category: str = Form("Other"),
    type: str = Form("Expense"),
    db: Session = Depends(get_db)
):
    new_tx = models.Finance(
        type=type,
        amount=amount,
        category=category,
        description="Quick Logged Dashboard Entry",
        date=datetime.date.today()
    )
    db.add(new_tx)
    db.commit()
    
    # Return just the updated today's expenses figure for the dashboard card update
    today = datetime.date.today()
    today_finances = db.query(models.Finance).filter(models.Finance.date == today, models.Finance.type == "Expense").all()
    today_expenses = sum(f.amount for f in today_finances)
    return HTMLResponse(content=f"${today_expenses:.2f}")

@app.delete("/finance/{tx_id}")
def delete_transaction(request: Request, tx_id: int, db: Session = Depends(get_db)):
    tx = db.query(models.Finance).filter(models.Finance.id == tx_id).first()
    if tx:
        db.delete(tx)
        db.commit()
    return render_finance_ledger(request, db)


# --- 4. BOOKMARKS ROUTERS ---

def render_bookmarks_grid(request: Request, db: Session, cat_filter: str = None):
    query = db.query(models.Bookmark)
    if cat_filter:
        query = query.filter(models.Bookmark.category == cat_filter)
    bookmarks = query.order_by(models.Bookmark.created_at.desc()).all()
    
    # Retrieve all unique categories for the filters
    all_categories = db.query(models.Bookmark.category).distinct().all()
    categories_list = [c[0] for c in all_categories if c[0]]
    
    return templates.TemplateResponse(
        "bookmarks.html",
        {
            "request": request,
            "active_page": "bookmarks",
            "bookmarks": bookmarks,
            "categories": categories_list
        }
    )

@app.get("/bookmarks", response_class=HTMLResponse)
def get_bookmarks_page(request: Request, db: Session = Depends(get_db)):
    return render_bookmarks_grid(request, db)

@app.get("/bookmarks/filter")
def filter_bookmarks(request: Request, cat: str = None, db: Session = Depends(get_db)):
    return render_bookmarks_grid(request, db, cat_filter=cat)

@app.post("/bookmarks/add")
def add_bookmark(
    request: Request,
    title: str = Form(...),
    url: str = Form(...),
    category: str = Form("General"),
    description: str = Form(None),
    db: Session = Depends(get_db)
):
    new_bookmark = models.Bookmark(
        title=title,
        url=url,
        category=category,
        description=description
    )
    db.add(new_bookmark)
    db.commit()
    return render_bookmarks_grid(request, db)

@app.delete("/bookmarks/{bookmark_id}")
def delete_bookmark(request: Request, bookmark_id: int, db: Session = Depends(get_db)):
    bookmark = db.query(models.Bookmark).filter(models.Bookmark.id == bookmark_id).first()
    if bookmark:
        db.delete(bookmark)
        db.commit()
    return render_bookmarks_grid(request, db)


# --- 5. HABITS ROUTERS ---

def render_habits_tracker(request: Request, db: Session):
    habits = db.query(models.Habit).all()
    today = datetime.date.today()
    
    completions = {}
    streaks = {}
    
    for habit in habits:
        # Check today's completion
        log_today = db.query(models.HabitLog).filter(
            models.HabitLog.habit_id == habit.id, 
            models.HabitLog.date == today
        ).first()
        completions[habit.id] = log_today.completed if log_today else False
        
        # Calculate streak (simple backward search)
        streak = 0
        check_date = today
        
        # If not completed today, let's check yesterday to see if streak is still active
        log = db.query(models.HabitLog).filter(models.HabitLog.habit_id == habit.id, models.HabitLog.date == check_date).first()
        if not log or not log.completed:
            check_date -= datetime.timedelta(days=1)
            
        while True:
            log = db.query(models.HabitLog).filter(models.HabitLog.habit_id == habit.id, models.HabitLog.date == check_date).first()
            if log and log.completed:
                streak += 1
                check_date -= datetime.timedelta(days=1)
            else:
                break
        streaks[habit.id] = streak
        
    return templates.TemplateResponse(
        "habits.html",
        {
            "request": request,
            "active_page": "habits",
            "habits": habits,
            "completions": completions,
            "streaks": streaks,
            "today_str": today.strftime('%Y-%m-%d')
        }
    )

@app.get("/habits", response_class=HTMLResponse)
def get_habits_page(request: Request, db: Session = Depends(get_db)):
    return render_habits_tracker(request, db)

@app.post("/habits/add")
def add_habit(
    request: Request,
    name: str = Form(...),
    description: str = Form(None),
    frequency: str = Form("Daily"),
    db: Session = Depends(get_db)
):
    new_habit = models.Habit(name=name, description=description, frequency=frequency)
    db.add(new_habit)
    db.commit()
    return render_habits_tracker(request, db)

@app.post("/habits/{habit_id}/toggle")
def toggle_habit(request: Request, habit_id: int, db: Session = Depends(get_db)):
    today = datetime.date.today()
    log = db.query(models.HabitLog).filter(
        models.HabitLog.habit_id == habit_id, 
        models.HabitLog.date == today
    ).first()
    
    if log:
        log.completed = not log.completed
    else:
        log = models.HabitLog(habit_id=habit_id, date=today, completed=True)
        db.add(log)
        
    db.commit()
    return render_habits_tracker(request, db)

@app.delete("/habits/{habit_id}")
def delete_habit(request: Request, habit_id: int, db: Session = Depends(get_db)):
    habit = db.query(models.Habit).filter(models.Habit.id == habit_id).first()
    if habit:
        db.delete(habit)
        db.commit()
    return render_habits_tracker(request, db)


# --- 6. FITNESS ROUTERS ---

def render_fitness_logs(request: Request, db: Session):
    logs = db.query(models.FitnessLog).order_by(models.FitnessLog.date.desc(), models.FitnessLog.id.desc()).all()
    return templates.TemplateResponse(
        "fitness.html",
        {
            "request": request,
            "active_page": "fitness",
            "logs": logs
        }
    )

@app.get("/fitness", response_class=HTMLResponse)
def get_fitness_page(request: Request, db: Session = Depends(get_db)):
    return render_fitness_logs(request, db)

@app.post("/fitness/add")
def add_fitness_log(
    request: Request,
    workout_type: str = Form(...),
    duration: int = Form(...),
    weight: float = Form(None),
    details: str = Form(None),
    date: str = Form(...),
    db: Session = Depends(get_db)
):
    parsed_date = datetime.date.today()
    if date:
        try:
            parsed_date = datetime.datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            pass
            
    new_log = models.FitnessLog(
        workout_type=workout_type,
        duration=duration,
        weight=weight,
        details=details,
        date=parsed_date
    )
    db.add(new_log)
    db.commit()
    return render_fitness_logs(request, db)

@app.delete("/fitness/{log_id}")
def delete_fitness_log(request: Request, log_id: int, db: Session = Depends(get_db)):
    log = db.query(models.FitnessLog).filter(models.FitnessLog.id == log_id).first()
    if log:
        db.delete(log)
        db.commit()
    return render_fitness_logs(request, db)


# --- 7. RECIPES ROUTERS ---

def render_recipes_grid(request: Request, db: Session):
    recipes = db.query(models.Recipe).order_by(models.Recipe.created_at.desc()).all()
    return templates.TemplateResponse(
        "recipes.html",
        {
            "request": request,
            "active_page": "recipes",
            "recipes": recipes
        }
    )

@app.get("/recipes", response_class=HTMLResponse)
def get_recipes_page(request: Request, db: Session = Depends(get_db)):
    return render_recipes_grid(request, db)

@app.post("/recipes/add")
def add_recipe(
    request: Request,
    title: str = Form(...),
    prep_time: int = Form(None),
    cook_time: int = Form(None),
    servings: int = Form(None),
    ingredients: str = Form(None),
    instructions: str = Form(None),
    db: Session = Depends(get_db)
):
    new_recipe = models.Recipe(
        title=title,
        prep_time=prep_time,
        cook_time=cook_time,
        servings=servings,
        ingredients=ingredients,
        instructions=instructions
    )
    db.add(new_recipe)
    db.commit()
    return render_recipes_grid(request, db)

@app.delete("/recipes/{recipe_id}")
def delete_recipe(request: Request, recipe_id: int, db: Session = Depends(get_db)):
    recipe = db.query(models.Recipe).filter(models.Recipe.id == recipe_id).first()
    if recipe:
        db.delete(recipe)
        db.commit()
    return render_recipes_grid(request, db)


# --- 8. SECURE VAULT ROUTERS ---

def render_vault_grid(request: Request, db: Session):
    items = db.query(models.VaultItem).order_by(models.VaultItem.service_name.asc()).all()
    decrypted_passwords = {item.id: decrypt_password(item.encrypted_password) for item in items}
    return templates.TemplateResponse(
        "vault.html",
        {
            "request": request,
            "active_page": "vault",
            "items": items,
            "decrypted_passwords": decrypted_passwords
        }
    )

@app.get("/vault", response_class=HTMLResponse)
def get_vault_page(request: Request, db: Session = Depends(get_db)):
    return render_vault_grid(request, db)

@app.post("/vault/add")
def add_vault_item(
    request: Request,
    service_name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    url: str = Form(None),
    notes: str = Form(None),
    db: Session = Depends(get_db)
):
    encrypted = encrypt_password(password)
    new_item = models.VaultItem(
        service_name=service_name,
        username=username,
        encrypted_password=encrypted,
        url=url,
        notes=notes
    )
    db.add(new_item)
    db.commit()
    return render_vault_grid(request, db)

@app.delete("/vault/{item_id}")
def delete_vault_item(request: Request, item_id: int, db: Session = Depends(get_db)):
    item = db.query(models.VaultItem).filter(models.VaultItem.id == item_id).first()
    if item:
        db.delete(item)
        db.commit()
    return render_vault_grid(request, db)


# --- 9. SETTINGS & BACKUPS ROUTERS ---

@app.get("/settings", response_class=HTMLResponse)
def get_settings_page(request: Request, db: Session = Depends(get_db)):
    db_path = database.DATABASE_PATH
    db_size_kb = 0
    if os.path.exists(db_path):
        db_size_kb = round(os.path.getsize(db_path) / 1024, 2)
        
    table_counts = {
        "tasks": db.query(models.Task).count(),
        "notes": db.query(models.Note).count(),
        "finance": db.query(models.Finance).count(),
        "bookmarks": db.query(models.Bookmark).count(),
        "habits": db.query(models.Habit).count(),
        "habit_logs": db.query(models.HabitLog).count(),
        "fitness": db.query(models.FitnessLog).count(),
        "recipes": db.query(models.Recipe).count(),
        "vault": db.query(models.VaultItem).count(),
    }
    
    replica_url = os.getenv("LITESTREAM_REPLICA_URL", "gs://YOUR_GCS_BUCKET/db.sqlite")
    
    return templates.TemplateResponse(
        "settings.html",
        {
            "request": request,
            "active_page": "settings",
            "db_path": db_path,
            "db_size_kb": db_size_kb,
            "replica_url": replica_url,
            "table_counts": table_counts
        }
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
