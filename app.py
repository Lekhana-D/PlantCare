import os
import requests
from datetime import datetime, date, timedelta
from functools import wraps
from flask import Flask, render_template, redirect, url_for, request, flash, jsonify, abort, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from google import genai
from google.genai import types
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", os.path.join(BASE_DIR, "static", "uploads"))
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
DATABASE_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "plantcare.db"))
os.makedirs(os.path.dirname(os.path.abspath(DATABASE_PATH)), exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "plantcare-dev-key-change-before-deployment")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.abspath(DATABASE_PATH)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "info"

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    dark_mode = db.Column(db.Boolean, default=False)
    reminders_enabled = db.Column(db.Boolean, default=True)
    plants = db.relationship("Plant", backref="owner", cascade="all, delete-orphan")
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Plant(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(60), default="Indoor")
    description = db.Column(db.Text, default="")
    image = db.Column(db.String(255), default="")
    watering_days = db.Column(db.Integer, default=7)
    fertilizer_days = db.Column(db.Integer, default=30)
    last_watered = db.Column(db.Date, default=date.today)
    last_fertilized = db.Column(db.Date, default=date.today)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    reminders = db.relationship("Reminder", backref="plant", cascade="all, delete-orphan")
    journal_entries = db.relationship("JournalEntry", backref="plant", cascade="all, delete-orphan")

class Reminder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    plant_id = db.Column(db.Integer, db.ForeignKey("plant.id"), nullable=False)
    kind = db.Column(db.String(30), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    completed = db.Column(db.Boolean, default=False)
    completed_at = db.Column(db.DateTime)
    notified_at = db.Column(db.DateTime)

class PushSubscription(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    endpoint = db.Column(db.Text, unique=True, nullable=False)
    p256dh = db.Column(db.String(255), nullable=False)
    auth = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class JournalEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    plant_id = db.Column(db.Integer, db.ForeignKey("plant.id"), nullable=False)
    entry_date = db.Column(db.Date, default=date.today)
    notes = db.Column(db.Text, default="")
    image = db.Column(db.String(255), default="")

class CareGuide(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    scientific_name = db.Column(db.String(120), default="")
    category = db.Column(db.String(60), default="Houseplant")
    watering = db.Column(db.String(255), default="")
    sunlight = db.Column(db.String(255), default="")
    soil = db.Column(db.String(255), default="")
    fertilizer = db.Column(db.String(255), default="")
    tips = db.Column(db.Text, default="")
    image_url = db.Column(db.String(500), default="")

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def save_upload(file):
    if file and file.filename and allowed_file(file.filename):
        stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        filename = secure_filename(file.filename)
        final_name = f"{stamp}_{filename}"
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], final_name))
        return final_name
    return ""

def owned_plant(plant_id):
    plant = db.session.get(Plant, plant_id)
    if not plant or plant.user_id != current_user.id:
        abort(404)
    return plant

def sync_reminders(plant):
    """Create the next pending reminder of each type if one is not already pending."""
    for kind, days, last_date in [
        ("Watering", plant.watering_days, plant.last_watered),
        ("Fertilizing", plant.fertilizer_days, plant.last_fertilized)
    ]:
        pending = Reminder.query.filter_by(plant_id=plant.id, kind=kind, completed=False).first()
        if not pending and days and days > 0:
            due = last_date + timedelta(days=days)
            db.session.add(Reminder(plant_id=plant.id, kind=kind, due_date=due))

def seed_guides():
    if CareGuide.query.count():
        return
    guides = [
        ("Money Plant", "Epipremnum aureum", "Indoor", "Water when the top 2–3 cm of soil feels dry.", "Bright, indirect light; tolerates lower light.", "Well-draining potting mix.", "Feed lightly during active growth.", "Avoid waterlogged soil. Trim long vines to encourage fuller growth.", "https://images.unsplash.com/photo-1614594975525-e45190c55d0b?w=900"),
        ("Snake Plant", "Dracaena trifasciata", "Indoor", "Allow the soil to dry out fully between waterings.", "Indirect light to some direct sun; tolerates low light.", "Fast-draining cactus or succulent mix.", "Feed sparingly in spring and summer.", "Overwatering is a common cause of root rot.", "https://images.unsplash.com/photo-1593482892290-f54927ae2c2b?w=900"),
        ("Aloe Vera", "Aloe barbadensis miller", "Succulent", "Water deeply, then let the soil dry completely.", "Bright light; a few hours of gentle direct sun.", "Gritty, fast-draining succulent mix.", "Use diluted succulent fertilizer sparingly.", "Use a pot with drainage holes and avoid standing water.", "https://images.unsplash.com/photo-1501004318641-b39e6451bec6?w=900"),
        ("Peace Lily", "Spathiphyllum", "Flowering", "Keep lightly moist; water when the surface begins to dry.", "Medium to bright indirect light.", "Moisture-retentive but well-draining mix.", "Feed lightly during spring and summer.", "Keep away from harsh direct sun. Drooping can indicate thirst.", "https://images.unsplash.com/photo-1593691509543-c55fb32e5cee?w=900"),
        ("Monstera", "Monstera deliciosa", "Tropical", "Water when the top few centimetres of soil dry.", "Bright, indirect light.", "Chunky, airy aroid mix.", "Feed monthly during active growing season.", "Provide support as it matures and wipe leaves gently.", "https://images.unsplash.com/photo-1614594975525-e45190c55d0b?w=900"),
        ("Spider Plant", "Chlorophytum comosum", "Indoor", "Water when the top layer of soil dries.", "Bright, indirect light.", "General-purpose, well-draining potting mix.", "Feed lightly in spring and summer.", "Brown tips can be related to dry air or mineral build-up.", "https://images.unsplash.com/photo-1509423350716-97f9360b4e09?w=900"),
        ("Rubber Plant", "Ficus elastica", "Indoor", "Water when the upper soil layer has dried.", "Bright, indirect light.", "Well-draining indoor potting mix.", "Feed during spring and summer.", "Rotate periodically for even growth; avoid sudden temperature changes.", "https://images.unsplash.com/photo-1501004318641-b39e6451bec6?w=900"),
        ("Jade Plant", "Crassula ovata", "Succulent", "Let soil dry fully between waterings.", "Bright light with some direct sun.", "Fast-draining succulent mix.", "Feed lightly in the growing season.", "Avoid frequent watering, especially in cooler months.", "https://images.unsplash.com/photo-1509423350716-97f9360b4e09?w=900"),
        ("Areca Palm", "Dypsis lutescens", "Palm", "Keep slightly moist; do not leave roots sitting in water.", "Bright, filtered light.", "Rich, well-draining mix.", "Feed lightly during spring and summer.", "Protect from cold drafts and very dry air.", "https://images.unsplash.com/photo-1501004318641-b39e6451bec6?w=900"),
        ("ZZ Plant", "Zamioculcas zamiifolia", "Indoor", "Allow soil to dry between waterings.", "Low to bright indirect light.", "Loose, well-draining potting mix.", "Feed occasionally during active growth.", "Its rhizomes store water, so avoid overwatering.", "https://images.unsplash.com/photo-1593482892290-f54927ae2c2b?w=900")
    ]
    for g in guides:
        db.session.add(CareGuide(name=g[0], scientific_name=g[1], category=g[2], watering=g[3], sunlight=g[4], soil=g[5], fertilizer=g[6], tips=g[7], image_url=g[8]))

@app.context_processor
def inject_globals():
    return {"current_year": datetime.now().year}

@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Enter your name and email, and use a password with at least 8 characters.", "error")
        elif User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "error")
        else:
            user = User(name=name, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash("Welcome to PlantCare. Your account is ready.", "success")
            return redirect(url_for("home"))
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("home"))
        flash("Email or password was not recognised.", "error")
    return render_template("auth.html", mode="login")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))

@app.route("/home")
@login_required
def home():
    plants = Plant.query.filter_by(user_id=current_user.id).order_by(Plant.created_at.desc()).limit(4).all()

    reminders = Reminder.query.join(Plant).filter(
        Plant.user_id == current_user.id,
        Reminder.completed == False
    ).order_by(Reminder.due_date.asc()).limit(5).all()

    total = Plant.query.filter_by(user_id=current_user.id).count()
    completed = Reminder.query.join(Plant).filter(
        Plant.user_id == current_user.id,
        Reminder.completed == True
    ).count()

    # Seasonal recommendations
    month = date.today().month

    if month in [12, 1, 2]:
        season_title = "A little extra care for winter."
        season_description = "Cooler days call for a gentler approach to your indoor garden."
        seasonal_tips = [
            "Check the soil before watering. Many plants need less water during cooler months.",
            "Keep plants away from cold drafts and chilly windows.",
            "Make the most of available daylight by placing plants near bright windows.",
            "Avoid heavy fertilising while many plants are growing more slowly."
        ]
    elif month in [3, 4, 5]:
        season_title = "Help your plants through the summer."
        season_description = "Warmer days mean paying closer attention to heat, light and moisture."
        seasonal_tips = [
            "Check soil moisture more frequently as warm weather can dry pots faster.",
            "Protect delicate leaves from harsh afternoon sunlight.",
            "Keep plants away from hot windows and direct heat.",
            "Water according to soil moisture rather than a fixed daily schedule."
        ]
    elif month in [6, 7, 8, 9]:
        season_title = "Thoughtful care for the rainy season."
        season_description = "Humidity and rainfall make moisture management especially important."
        seasonal_tips = [
            "Check that pots and drainage holes are not holding excess water.",
            "Allow the top layer of soil to dry when appropriate for your plant.",
            "Ensure good airflow to help reduce fungal problems.",
            "Watch leaves for unusual spots or signs of pests."
        ]
    else:
        season_title = "A gentle transition for your plants."
        season_description = "As the weather changes, observe what your plants need."
        seasonal_tips = [
            "Check soil moisture before watering.",
            "Observe changes in sunlight and adjust plant placement if needed.",
            "Remove dead or damaged leaves.",
            "Check for pests and keep leaves clean."
        ]

    # Weather information
    city = request.args.get("city", "Bengaluru").strip() or "Bengaluru"
    weather = get_weather_data(city)

    return render_template(
        "home.html",
        plants=plants,
        reminders=reminders,
        total=total,
        completed=completed,
        today=date.today(),
        season_title=season_title,
        season_description=season_description,
        seasonal_tips=seasonal_tips,
        weather=weather
    )

@app.route("/plants")
@login_required
def plants():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    query = Plant.query.filter_by(user_id=current_user.id)
    if q:
        query = query.filter(Plant.name.ilike(f"%{q}%"))
    if category:
        query = query.filter_by(category=category)
    items = query.order_by(Plant.name.asc()).all()
    categories = [c[0] for c in db.session.query(Plant.category).filter_by(user_id=current_user.id).distinct().all()]
    return render_template("plants.html", plants=items, categories=categories, q=q, selected_category=category)

@app.route("/plants/add", methods=["GET", "POST"])
@app.route("/plants/<int:plant_id>/edit", methods=["GET", "POST"])
@login_required
def plant_form(plant_id=None):
    plant = owned_plant(plant_id) if plant_id else None
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Plant name is required.", "error")
            return render_template("plant_form.html", plant=plant)
        if plant is None:
            plant = Plant(user_id=current_user.id)
            db.session.add(plant)
        plant.name = name
        plant.category = request.form.get("category", "Indoor")
        plant.description = request.form.get("description", "").strip()
        try:
            plant.watering_days = max(1, min(365, int(request.form.get("watering_days", 7) or 7)))
            plant.fertilizer_days = max(1, min(365, int(request.form.get("fertilizer_days", 30) or 30)))
        except (TypeError, ValueError):
            flash("Reminder intervals must be whole numbers between 1 and 365 days.", "error")
            return render_template("plant_form.html", plant=plant)
        if request.form.get("last_watered"):
            plant.last_watered = datetime.strptime(request.form["last_watered"], "%Y-%m-%d").date()
        if request.form.get("last_fertilized"):
            plant.last_fertilized = datetime.strptime(request.form["last_fertilized"], "%Y-%m-%d").date()
        image = save_upload(request.files.get("image"))
        if image:
            plant.image = image
        db.session.flush()
        sync_reminders(plant)
        db.session.commit()
        flash("Plant saved successfully.", "success")
        return redirect(url_for("plant_detail", plant_id=plant.id))
    return render_template("plant_form.html", plant=plant)

@app.route("/plants/<int:plant_id>")
@login_required
def plant_detail(plant_id):
    plant = owned_plant(plant_id)
    reminders = Reminder.query.filter_by(plant_id=plant.id).order_by(Reminder.due_date.asc()).all()
    entries = JournalEntry.query.filter_by(plant_id=plant.id).order_by(JournalEntry.entry_date.desc()).limit(4).all()
    return render_template("plant_detail.html", plant=plant, reminders=reminders, entries=entries)

@app.route("/plants/<int:plant_id>/delete", methods=["POST"])
@login_required
def delete_plant(plant_id):
    plant = owned_plant(plant_id)
    db.session.delete(plant)
    db.session.commit()
    flash("Plant deleted from your collection.", "success")
    return redirect(url_for("plants"))

@app.route("/reminders")
@login_required
def reminders():
    items = Reminder.query.join(Plant).filter(Plant.user_id == current_user.id).order_by(Reminder.completed.asc(), Reminder.due_date.asc()).all()
    return render_template("reminders.html", reminders=items)

@app.route("/reminders/<int:reminder_id>/complete", methods=["POST"])
@login_required
def complete_reminder(reminder_id):
    reminder = Reminder.query.join(Plant).filter(Reminder.id == reminder_id, Plant.user_id == current_user.id).first_or_404()
    reminder.completed = True
    reminder.completed_at = datetime.utcnow()
    if reminder.kind == "Watering":
        reminder.plant.last_watered = date.today()
    else:
        reminder.plant.last_fertilized = date.today()
    db.session.commit()
    sync_reminders(reminder.plant)
    db.session.commit()
    flash(f"{reminder.kind} marked as complete.", "success")
    return redirect(request.referrer or url_for("reminders"))

@app.route("/guide")
@login_required
def guide():
    q = request.args.get("q", "").strip()
    query = CareGuide.query
    if q:
        query = query.filter(CareGuide.name.ilike(f"%{q}%"))
    return render_template("guide.html", guides=query.order_by(CareGuide.name.asc()).all(), q=q)

@app.route("/guide/<int:guide_id>")
@login_required
def guide_detail(guide_id):
    item = db.session.get(CareGuide, guide_id)
    if not item:
        abort(404)
    return render_template("guide_detail.html", item=item)

@app.route("/help", methods=["GET", "POST"])
@login_required
def plant_help():
    if request.method == "POST":
        image = save_upload(request.files.get("image"))
        issue = request.form.get("issue", "").strip()

        if not image and not issue:
            flash("Upload a photograph or describe the concern to continue.", "error")
        else:
            suggestions = make_suggestions(issue)
            diagnosis = ""

            if image:
                image_path = os.path.join(app.config["UPLOAD_FOLDER"], image)
                diagnosis = analyze_plant_image(image_path, issue)

            flash("Plant health guidance is ready.", "success")

            return render_template(
                "plant_help.html",
                uploaded=image,
                issue=issue,
                suggestions=suggestions,
                diagnosis=diagnosis
            )

    return render_template(
        "plant_help.html",
        uploaded=None,
        issue="",
        suggestions=[],
        diagnosis=""
    )

def make_suggestions(issue):
    text = (issue or "").lower()
    suggestions = []
    if any(w in text for w in ["yellow", "yellowing"]):
        suggestions = ["Check whether the soil is staying wet for too long.", "Confirm that the pot has drainage holes.", "Review light conditions and inspect the undersides of leaves for pests."]
    elif any(w in text for w in ["brown", "crispy", "dry tip"]):
        suggestions = ["Check soil moisture before watering.", "Keep the plant away from harsh afternoon sun or hot air vents.", "Consider whether the room air is very dry."]
    elif any(w in text for w in ["droop", "wilting", "wilt"]):
        suggestions = ["Check soil moisture; both very dry and waterlogged soil can cause drooping.", "Check that excess water can drain freely.", "Look for recent changes in light or temperature."]
    else:
        suggestions = ["Check soil moisture before deciding to water.", "Provide the light conditions suitable for the plant species.", "Inspect leaves and stems for pests, spots or unusual changes.", "If the plant continues to decline, consult a local gardening expert."]
    return suggestions

def get_weather_data(city):
    try:
        # Find the city's coordinates
        geo_url = "https://geocoding-api.open-meteo.com/v1/search"
        geo_response = requests.get(
            geo_url,
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            timeout=10
        )
        geo_response.raise_for_status()
        locations = geo_response.json().get("results", [])

        if not locations:
            return {"error": "City not found. Please check the city name."}

        location = locations[0]
        latitude = location["latitude"]
        longitude = location["longitude"]

        # Get current weather
        weather_url = "https://api.open-meteo.com/v1/forecast"
        weather_response = requests.get(
            weather_url,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,relative_humidity_2m,precipitation,rain,weather_code",
                "timezone": "auto"
            },
            timeout=10
        )
        weather_response.raise_for_status()
        current = weather_response.json()["current"]

        temperature = current["temperature_2m"]
        humidity = current["relative_humidity_2m"]
        rain = current["precipitation"]

        tips = []

        if temperature >= 35:
            tips.append("High temperatures: protect plants from harsh afternoon sunlight.")
        elif temperature <= 15:
            tips.append("Cool weather: keep sensitive plants away from cold drafts.")

        if rain > 0:
            tips.append("Rain detected: check soil moisture before watering your plants.")

        if humidity >= 80:
            tips.append("High humidity: improve airflow around plants and watch for fungal growth.")
        elif humidity <= 35:
            tips.append("Low humidity: check whether moisture-loving plants need extra humidity.")

        if not tips:
            tips.append("Weather looks moderate. Check each plant's soil before watering.")

        return {
            "city": location["name"],
            "temperature": temperature,
            "humidity": humidity,
            "rain": rain,
            "tips": tips
        }

    except requests.RequestException:
        return {"error": "Weather service is temporarily unavailable. Please try again."}
    except (KeyError, ValueError):
        return {"error": "Unable to read weather information right now."}
    
def analyze_plant_image(image_path, issue=""):
    if not client:
        return "Plant Doctor is currently unavailable. Please try again later."

    import time

    try:
        with open(image_path, "rb") as image_file:
            image_bytes = image_file.read()

        extension = os.path.splitext(image_path)[1].lower()
        mime_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp"
        }.get(extension)

        if not mime_type:
            return "Unsupported image format."

        prompt = f"""
        You are PlantCare's plant health assistant.
        Examine the plant photograph and user observations.

        User observations: {issue or "None provided."}

        Explain:
        1. Visible symptoms and possible plant identity.
        2. Possible causes.
        3. Treatment and care recommendations.
        4. Prevention.

        Do not claim a confirmed disease diagnosis.
        Use simple language and clear headings.
        """

        models = [
            "gemini-3.8-flash",
            "gemini-3.7-flash",
            "gemini-3.5-flash"
        ]

        for model in models:
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=[
                        prompt,
                        types.Part.from_bytes(
                            data=image_bytes,
                            mime_type=mime_type
                        )
                    ]
                )

                if response.text:
                    app.logger.info("Plant Doctor used model: %s", model)
                    return response.text

            except Exception as error:
                status = getattr(error, "code", None) or getattr(error, "status_code", None)

                if status in (429, 500, 503, 504):
                    app.logger.warning("Model %s unavailable (%s). Trying next model.", model, status)
                    time.sleep(2)
                    continue

            raise

        return "Plant Doctor is temporarily unavailable. Please try again later."

    except Exception:
        app.logger.exception("Plant Doctor image analysis failed")
        return "We couldn't analyse this photograph right now. Please try again."
    
@app.route("/journal", methods=["GET", "POST"])
@login_required
def journal():
    user_plants = Plant.query.filter_by(user_id=current_user.id).order_by(Plant.name.asc()).all()
    if request.method == "POST":
        plant = owned_plant(int(request.form.get("plant_id", 0)))
        entry = JournalEntry(plant_id=plant.id, notes=request.form.get("notes", "").strip())
        if request.form.get("entry_date"):
            entry.entry_date = datetime.strptime(request.form["entry_date"], "%Y-%m-%d").date()
        entry.image = save_upload(request.files.get("image"))
        db.session.add(entry)
        db.session.commit()
        flash("Journal entry saved.", "success")
        return redirect(url_for("journal"))
    entries = JournalEntry.query.join(Plant).filter(Plant.user_id == current_user.id).order_by(JournalEntry.entry_date.desc()).all()
    return render_template("journal.html", plants=user_plants, entries=entries, today=date.today().isoformat())

@app.route("/history")
@login_required
def history():
    items = Reminder.query.join(Plant).filter(Plant.user_id == current_user.id, Reminder.completed == True).order_by(Reminder.completed_at.desc()).all()
    return render_template("history.html", reminders=items)

@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        current_user.dark_mode = request.form.get("dark_mode") == "on"
        current_user.reminders_enabled = request.form.get("reminders_enabled") == "on"
        db.session.commit()
        flash("Preferences saved.", "success")
        return redirect(url_for("settings"))
    return render_template("settings.html", vapid_public_key=os.environ.get("VAPID_PUBLIC_KEY", ""), push_ready=bool(os.environ.get("VAPID_PUBLIC_KEY") and os.environ.get("VAPID_PRIVATE_KEY")))

@app.route("/api/push/public-key")
def push_public_key():
    key = os.environ.get("VAPID_PUBLIC_KEY", "")
    if not key:
        return jsonify({"error": "Push notifications are not configured on the server."}), 503
    return jsonify({"publicKey": key})

@app.route("/api/push/subscribe", methods=["POST"])
@login_required
def push_subscribe():
    if not (os.environ.get("VAPID_PUBLIC_KEY") and os.environ.get("VAPID_PRIVATE_KEY")):
        return jsonify({"error": "The server administrator must configure VAPID keys first."}), 503
    data = request.get_json(silent=True) or {}
    endpoint = (data.get("endpoint") or "").strip()
    keys = data.get("keys") or {}
    p256dh, auth = keys.get("p256dh"), keys.get("auth")
    if not endpoint.startswith("https://") or not p256dh or not auth:
        return jsonify({"error": "Invalid push subscription."}), 400
    sub = PushSubscription.query.filter_by(endpoint=endpoint).first()
    if sub is None:
        sub = PushSubscription(user_id=current_user.id, endpoint=endpoint, p256dh=p256dh, auth=auth)
        db.session.add(sub)
    else:
        sub.user_id, sub.p256dh, sub.auth = current_user.id, p256dh, auth
    db.session.commit()
    return jsonify({"ok": True, "message": "This browser is subscribed to PlantCare reminders."})

@app.route("/api/push/unsubscribe", methods=["POST"])
@login_required
def push_unsubscribe():
    data = request.get_json(silent=True) or {}
    endpoint = (data.get("endpoint") or "").strip()
    sub = PushSubscription.query.filter_by(user_id=current_user.id, endpoint=endpoint).first()
    if sub:
        db.session.delete(sub)
        db.session.commit()
    return jsonify({"ok": True})

@app.route("/service-worker.js")
def service_worker():
    return send_from_directory(os.path.join(BASE_DIR, "static", "js"), "service-worker.js", mimetype="application/javascript")

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

@app.route("/api/reminders")
@login_required
def api_reminders():
    items = Reminder.query.join(Plant).filter(
        Plant.user_id == current_user.id,
        Reminder.completed.is_(False),
        Reminder.due_date <= date.today()
    ).order_by(Reminder.due_date.asc()).all() if current_user.reminders_enabled else []
    return jsonify([{"id": r.id, "plant": r.plant.name, "kind": r.kind, "due": r.due_date.isoformat()} for r in items])

@app.route("/api/plants")
@login_required
def api_plants():
    items = Plant.query.filter_by(user_id=current_user.id).order_by(Plant.name.asc()).all()
    return jsonify([{
        "id": p.id, "name": p.name, "category": p.category,
        "watering_days": p.watering_days, "fertilizer_days": p.fertilizer_days,
        "last_watered": p.last_watered.isoformat() if p.last_watered else None,
        "last_fertilized": p.last_fertilized.isoformat() if p.last_fertilized else None
    } for p in items])

def send_due_push_notifications():
    """Send each due reminder once. Runs in the Flask server process every minute."""
    if not (os.environ.get("VAPID_PUBLIC_KEY") and os.environ.get("VAPID_PRIVATE_KEY")):
        return
    from pywebpush import webpush, WebPushException
    with app.app_context():
        now = datetime.now()  # server's local time; set the host timezone to the user's timezone
        if now.hour < 9:
            return
        due = Reminder.query.join(Plant).join(User).filter(
            Reminder.completed.is_(False), Reminder.notified_at.is_(None),
            Reminder.due_date <= date.today(), User.reminders_enabled.is_(True)
        ).all()
        for reminder in due:
            subscriptions = PushSubscription.query.filter_by(user_id=reminder.plant.owner.id).all()
            if not subscriptions:
                continue
            payload = {
                "title": f"{reminder.kind} reminder · PlantCare",
                "body": f"It's time to care for {reminder.plant.name}.",
                "url": url_for("reminders", _external=True)
            }
            sent = False
            for sub in subscriptions:
                try:
                    webpush(
                        subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                        data=__import__("json").dumps(payload),
                        vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                        vapid_claims={"sub": os.environ.get("VAPID_CLAIMS_EMAIL", "mailto:admin@example.com")}
                    )
                    sent = True
                except WebPushException as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    if status in (404, 410):
                        db.session.delete(sub)
            if sent:
                reminder.notified_at = now
        db.session.commit()


def start_push_scheduler():
    """Start a single in-process scheduler. Keep this Flask process running for delivery."""
    from apscheduler.schedulers.background import BackgroundScheduler
    scheduler = BackgroundScheduler(daemon=True)
    scheduler.add_job(send_due_push_notifications, "interval", minutes=1, id="plantcare-push", max_instances=1, coalesce=True)
    scheduler.start()
    return scheduler

@app.errorhandler(413)
def too_large(_):
    flash("Image is too large. Please upload an image smaller than 5 MB.", "error")
    return redirect(request.referrer or url_for("home"))

with app.app_context():
    db.create_all()
    # Lightweight migration for databases created by earlier PlantCare versions.
    reminder_columns = {row[1] for row in db.session.execute(db.text("PRAGMA table_info(reminder)")).fetchall()}
    if "notified_at" not in reminder_columns:
        db.session.execute(db.text("ALTER TABLE reminder ADD COLUMN notified_at DATETIME"))
    db.session.commit()
    seed_guides()
    db.session.commit()

if __name__ == "__main__":
    scheduler = start_push_scheduler()
    app.run(debug=False, use_reloader=False)
