import streamlit as st
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langgraph.graph import StateGraph, END
from typing import TypedDict, List, Dict, Optional, Literal
from PIL import Image
import io
import base64
import json
import pandas as pd
import time
from datetime import datetime, timedelta
import os
import requests
from geopy.geocoders import Nominatim
from geopy.distance import geodesic
from dotenv import load_dotenv
from supabase import create_client, Client
import hashlib
from pymongo import MongoClient
from streamlit.components.v1 import html
import matplotlib.pyplot as plt
import numpy as np
import random
import seaborn as sns

load_dotenv()

# MongoDB connection
uri = "mongodb+srv://turinkumarj:MLJdrPqb8PE75vh5@ibmproj.5xtktn8.mongodb.net/?retryWrites=true&w=majority&appName=IBMProj"
client = MongoClient(uri)
db = client['FoodConnect']
users_collection = db['users']
impact_collection = db['impact_scores']

navbar_css = """
<style>
    /* Navbar styling */
    .navbar {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 0.5rem 1rem;
        background-color: #2E86AB;
        color: white;
        box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        position: sticky;
        top: 0;
        z-index: 1000;
        margin-bottom: 2rem;
    }
    
    .navbar-title {
        font-size: 1.5rem;
        font-weight: bold;
        color: white;
        text-decoration: none;
    }
    
    .navbar-buttons {
        display: flex;
        gap: 1rem;
    }
    
    .navbar-button {
        background-color: transparent;
        color: white;
        border: 1px solid white;
        border-radius: 20px;
        padding: 0.5rem 1rem;
        cursor: pointer;
        transition: all 0.3s;
        font-size: 0.9rem;
    }
    
    .navbar-button:hover {
        background-color: rgba(255,255,255,0.1);
    }
    
    /* Main content styling */
    .main-content {
        padding: 1rem;
    }
    
    /* Card styling */
    .card {
        border-radius: 10px;
        box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        padding: 1.5rem;
        margin-bottom: 1.5rem;
        background-color: white;
    }
    
    /* Tab styling */
    .stTabs [data-baseweb="tab-list"] {
        gap: 10px;
    }
    
    .stTabs [data-baseweb="tab"] {
        padding: 8px 16px;
        border-radius: 20px;
        background-color: #f0f2f6;
        transition: all 0.3s;
    }
    
    .stTabs [aria-selected="true"] {
        background-color: #2E86AB;
        color: white;
    }
    
    /* Auth modal styling */
    .auth-modal {
        position: fixed;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        background-color: white;
        padding: 2rem;
        border-radius: 10px;
        box-shadow: 0 4px 20px rgba(0,0,0,0.2);
        z-index: 1001;
        width: 90%;
        max-width: 400px;
    }
    
    .auth-modal-overlay {
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        bottom: 0;
        background-color: rgba(0,0,0,0.5);
        z-index: 1000;
    }
    
    /* Close button */
    .close-button {
        position: absolute;
        top: 10px;
        right: 10px;
        background: none;
        border: none;
        font-size: 1.2rem;
        cursor: pointer;
    }
</style>
"""


# Authentication functions
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def create_user(username, password, email, location):
    if users_collection.find_one({"username": username}):
        return False, "Username already exists"
    if users_collection.find_one({"email": email}):
        return False, "Email already registered"
    
    user_data = {
        "user_id": str(hashlib.md5(f"{username}{email}".encode()).hexdigest()),
        "username": username,
        "password": hash_password(password),
        "email": email,
        "location": location,
        "created_at": datetime.now(),
        "last_login": datetime.now(),
        "badges": [],
        "is_champion": False,
        "impact_score": 0
    }
    
    users_collection.insert_one(user_data)
    return True, "User created successfully"

def authenticate_user(username, password):
    user = users_collection.find_one({"username": username})
    if not user:
        return None, "User not found"
    if user['password'] != hash_password(password):
        return None, "Incorrect password"
    
    # Update last login
    users_collection.update_one(
        {"username": username},
        {"$set": {"last_login": datetime.now()}}
    )
    
    return user['user_id'], "Authentication successful"

# Impact tracking functions
def calculate_impact_score(user_id):
    user_actions = list(impact_collection.find({"user_id": user_id}))
    if not user_actions:
        return 0
    
    total_score = 0
    for action in user_actions:
        if action['action_type'] == 'food_donation':
            total_score += action.get('quantity', 1) * 10  # 10 points per donation
        elif action['action_type'] == 'healthy_meal':
            total_score += action.get('quantity', 1) * 5   # 5 points per healthy meal
        elif action['action_type'] == 'local_purchase':
            total_score += action.get('quantity', 1) * 3   # 3 points per local purchase
        elif action['action_type'] == 'volunteer_hours':
            total_score += action.get('quantity', 1) * 20  # 20 points per volunteer hour
    
    # Add bonus for consecutive days of activity
    if len(user_actions) >= 3:
        dates = sorted([action['timestamp'] for action in user_actions])
        consecutive_days = 1
        max_consecutive = 1
        for i in range(1, len(dates)):
            if (dates[i] - dates[i-1]).days == 1:
                consecutive_days += 1
                max_consecutive = max(max_consecutive, consecutive_days)
            else:
                consecutive_days = 1
        if max_consecutive >= 3:
            total_score += max_consecutive * 5  # 5 bonus points per consecutive day
    
    return total_score

def track_user_action(user_id, action_type, quantity=1, location=None):
    if not user_id:
        return False
    
    user = users_collection.find_one({"user_id": user_id})
    if not user:
        return False
    
    action_data = {
        "user_id": user_id,
        "action_type": action_type,
        "quantity": quantity,
        "timestamp": datetime.now(),
        "location": location or user.get('location', 'Unknown')
    }
    
    impact_collection.insert_one(action_data)
    
    # Update user's impact score
    new_score = calculate_impact_score(user_id)
    users_collection.update_one(
        {"user_id": user_id},
        {"$set": {"impact_score": new_score}}
    )
    
    # Check for champion promotion
    if new_score >= 100 and not user.get('is_champion', False):
        users_collection.update_one(
            {"user_id": user_id},
            {"$set": {
                "is_champion": True,
                "champion_since": datetime.now(),
                "badges": user.get('badges', []) + ["Local Champion"]
            }}
        )
        return True
    return False

def initialize_services():
    services = {
        'supabase': None,
        'twilio': None,
        'gemini': None
    }
    
    try:
        supabase_url = os.getenv("SUPABASE_URL", "").strip()
        supabase_key = os.getenv("SUPABASE_KEY", "").strip()
        
        if supabase_url and supabase_key:
            services['supabase'] = create_client(supabase_url, supabase_key)
    except Exception as e:
        st.warning(f"Supabase connection failed: {str(e)}")
    
    try:
        twilio_account_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        twilio_auth_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        twilio_whatsapp_number = os.getenv("TWILIO_WHATSAPP_NUMBER", "").strip()
        
        if twilio_account_sid and twilio_auth_token and twilio_whatsapp_number:
            from twilio.rest import Client as TwilioClient
            services['twilio'] = TwilioClient(twilio_account_sid, twilio_auth_token)
    except Exception as e:
        st.warning(f"Twilio initialization failed: {str(e)}")
    
    try:
        google_api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        if google_api_key:
            os.environ["GOOGLE_API_KEY"] = google_api_key
            services['gemini'] = ChatGoogleGenerativeAI(model="gemini-1.5-flash", temperature=0.7)
    except Exception as e:
        st.warning(f"Google Gemini initialization failed: {str(e)}")
    
    return services

services = initialize_services()
supabase = services['supabase']
twilio_client = services['twilio']
model = services['gemini']

def initialize_tables():
    if not supabase:
        return
    
    try:
        # First check if tables exist by trying to select from them
        existing_tables = []
        try:
            supabase.table("receivers").select("*").limit(1).execute()
            existing_tables.append("receivers")
        except:
            pass
            
        try:
            supabase.table("delivery_partners").select("*").limit(1).execute()
            existing_tables.append("delivery_partners")
        except:
            pass
            
        try:
            supabase.table("suppliers").select("*").limit(1).execute()
            existing_tables.append("suppliers")
        except:
            pass
            
        try:
            supabase.table("orders").select("*").limit(1).execute()
            existing_tables.append("orders")
        except:
            pass
            
        try:
            supabase.table("nutrition_data").select("*").limit(1).execute()
            existing_tables.append("nutrition_data")
        except:
            pass
        
        # Create tables if they don't exist
        if 'receivers' not in existing_tables:
            supabase.table("receivers").insert([
                {"id": 1, "name": "Sunshine Old Age Home", "location": "Downtown", "contact": "+1234567890"},
                {"id": 2, "name": "Hope NGO", "location": "Uptown", "contact": "+1987654321"},
                {"id": 3, "name": "Community Kitchen", "location": "Midtown", "contact": "+1122334455"}
            ]).execute()
        
        if 'delivery_partners' not in existing_tables:
            supabase.table("delivery_partners").insert([
                {"id": 1, "name": "John Delivery", "location": "Downtown", "available": True, "contact": "+1555666777", "vehicle": "Bike", "capacity": "Small"},
                {"id": 2, "name": "Sarah Courier", "location": "Uptown", "available": True, "contact": "+1888999000", "vehicle": "Car", "capacity": "Medium"},
                {"id": 3, "name": "Mike Transport", "location": "Midtown", "available": True, "contact": "+1444333222", "vehicle": "Truck", "capacity": "Large"}
            ]).execute()
            
        if 'suppliers' not in existing_tables:
            supabase.table("suppliers").insert({
                "supplier_name": "Sample Supplier",
                "food_item": "Sample Food",
                "quantity": "1 kg",
                "location": "Downtown",
                "status": "available"
            }).execute()
            
        if 'orders' not in existing_tables:
            supabase.table("orders").insert({
                "supplier_id": 1,
                "food_item": "Sample Order",
                "status": "pending"
            }).execute()
            
        if 'nutrition_data' not in existing_tables:
            supabase.table("nutrition_data").insert({
                "user_data": {"sample": "data"},
                "advice": "Sample advice"
            }).execute()
            
    except Exception as e:
        st.warning(f"Database initialization error: {str(e)}")

    # Add this to your initialize_tables() function after the existing table creations
    try:
        # Check if impact_scores table exists
        try:
            supabase.table("impact_scores").select("*").limit(1).execute()
        except:
            # Create impact_scores table if it doesn't exist
            supabase.table("impact_scores").insert([
                {
                    "user_id": "supplier_1",
                    "user_type": "supplier",
                    "meals_provided": 42,
                    "co2_saved_kg": 12.5,
                    "food_waste_reduced_kg": 18.7,
                    "impact_score": 85,
                    "last_updated": datetime.now().isoformat()
                },
                {
                    "user_id": "receiver_1",
                    "user_type": "receiver",
                    "meals_provided": 120,
                    "co2_saved_kg": 35.8,
                    "food_waste_reduced_kg": 42.3,
                    "impact_score": 210,
                    "last_updated": datetime.now().isoformat()
                }
            ]).execute()
        
        # Check if local_champions table exists
        try:
            supabase.table("local_champions").select("*").limit(1).execute()
        except:
            # Create local_champions table if it doesn't exist
            supabase.table("local_champions").insert([
                {
                    "user_id": "supplier_1",
                    "user_name": "Organic Farm Co.",
                    "location": "Downtown",
                    "impact_score": 85,
                    "champion_level": 1,
                    "badges": ["Eco Warrior"],
                    "joined_date": (datetime.now() - timedelta(days=30)).isoformat(),
                    "last_active": datetime.now().isoformat()
                }
            ]).execute()
    except Exception as e:
        st.warning(f"Impact tracking tables initialization error: {str(e)}")

initialize_tables()

def send_whatsapp_message(to: str, message: str):
    if not twilio_client:
        return None
        
    try:
        if not to.startswith('whatsapp:'):
            to = f'whatsapp:{to}'
            
        message = twilio_client.messages.create(
            body=message,
            from_=f'whatsapp:{os.getenv("TWILIO_WHATSAPP_NUMBER")}',
            to=to
        )
        return message.sid
    except Exception as e:
        st.warning(f"Failed to send WhatsApp message: {str(e)}")
        return None

def geocode_location(location: str):
    try:
        geolocator = Nominatim(user_agent="foodconnect")
        location = geolocator.geocode(location)
        return (location.latitude, location.longitude) if location else (None, None)
    except Exception as e:
        st.warning(f"Geocoding failed: {str(e)}")
        return (None, None)

def find_local_suppliers(food_items: List[str], location: str, radius_km: int = 10):
    try:
        mock_suppliers = []
        for item in food_items[:3]: 
            mock_suppliers.append({
                "name": f"Organic {item.capitalize()} Supplier",
                "address": f"123 {location} Main St, {location}",
                "phone": "+15551234567",
                "location": location,
                "food_items": [item],
                "source": "Mock Data"
            })
        return mock_suppliers
    except Exception as e:
        st.warning(f"Failed to find local suppliers: {str(e)}")
        return []

def generate_nutrition_advice(user_data: dict) -> str:
    if not model:
        return "AI service is currently unavailable."
    
    try:
        prompt = ChatPromptTemplate.from_template("""
        You are a certified professional nutritionist. Based on the following user information:
        - Age: {age}
        - Gender: {gender}
        - Weight: {weight} kg
        - Height: {height} cm
        - Activity Level: {activity_level}
        - Dietary Preferences: {dietary_preferences}
        - Health Conditions: {health_conditions}
        - Goals: {goals}

        Provide detailed, personalized nutrition advice including:
        1. Recommended daily calorie intake
        2. Macronutrient breakdown (carbs, proteins, fats)
        3. Specific food recommendations (list at least 5 specific foods)
        4. Foods to avoid
        5. Meal timing suggestions
        6. Hydration advice
        
        Make sure to address any health conditions mentioned and align with the user's goals.
        Provide your response in clear, professional markdown format with bullet points.
        """)
        
        chain = prompt | model | StrOutputParser()
        return chain.invoke(user_data)
    except Exception as e:
        st.warning(f"Failed to generate nutrition advice: {str(e)}")
        return "Could not generate nutrition advice at this time."
    
def generate_impact_data(user_id):
    """Generate realistic simulated impact data for demonstration purposes"""
    action_types = ['food_donation', 'healthy_meal', 'local_purchase', 'volunteer_hours']
    actions = []
    
    # Generate between 5-20 random actions
    for _ in range(random.randint(5, 20)):
        action_type = random.choice(action_types)
        quantity = random.randint(1, 10)
        days_ago = random.randint(1, 90)
        timestamp = datetime.now() - timedelta(days=days_ago)
        
        actions.append({
            "user_id": user_id,
            "action_type": action_type,
            "quantity": quantity,
            "timestamp": timestamp,
            "location": random.choice(["Downtown", "Uptown", "Midtown", "Eastside", "Westside"])
        })
    
    return actions

def calculate_impact_score(user_id):
    """Calculate a user's total impact score based on their actions"""
    # Define point values for different actions
    POINT_VALUES = {
        'food_donation': 10,      # 10 points per donation
        'healthy_meal': 5,        # 5 points per healthy meal
        'local_purchase': 3,      # 3 points per local purchase
        'volunteer_hours': 20,    # 20 points per volunteer hour
        'food_listing': 7,        # 7 points for listing food
        'nutrition_advice': 2     # 2 points for getting nutrition advice
    }
    
    # Get user's actions from database
    user_actions = list(impact_collection.find({"user_id": user_id}))
    
    # If no actions, return 0 or generate simulated data
    if not user_actions:
        return generate_simulated_score(user_id)  # We'll add this function next
    
    total_score = 0
    
    # Calculate base score
    for action in user_actions:
        action_type = action.get('action_type')
        quantity = action.get('quantity', 1)  # Default to 1 if quantity not specified
        total_score += POINT_VALUES.get(action_type, 0) * quantity
    
    # Add bonus for consecutive activity days
    if len(user_actions) >= 3:
        dates = sorted([action['timestamp'] for action in user_actions if 'timestamp' in action])
        if dates:
            consecutive_days = 1
            max_consecutive = 1
            for i in range(1, len(dates)):
                if (dates[i] - dates[i-1]).days == 1:
                    consecutive_days += 1
                    max_consecutive = max(max_consecutive, consecutive_days)
                else:
                    consecutive_days = 1
            if max_consecutive >= 3:
                total_score += max_consecutive * 5  # 5 bonus points per consecutive day
    
    return total_score

def generate_simulated_score(user_id):
    """Generate a realistic simulated score for new users"""
    # Base score between 20-100 for new users
    base_score = random.randint(20, 100)
    
    # Random bonus based on potential actions
    bonus = sum([
        random.randint(0, 5) * 10,   # 0-5 food donations (10 pts each)
        random.randint(0, 10) * 5,   # 0-10 healthy meals (5 pts each)
        random.randint(0, 7) * 3,    # 0-7 local purchases (3 pts each)
        random.randint(0, 3) * 20    # 0-3 volunteer hours (20 pts each)
    ])
    
    # Small chance of being a high scorer
    if random.random() < 0.1:  # 10% chance
        bonus *= 2
    
    return base_score + bonus

def extract_food_items(advice: str) -> List[str]:
    if not model:
        return []
    
    try:
        prompt = ChatPromptTemplate.from_template("""
        Extract ONLY the specific food items recommended in this nutrition advice. 
        Return as a JSON list with no additional text or explanation.
        
        Nutrition Advice:
        {advice}
        """)
        
        chain = prompt | model | StrOutputParser()
        foods = json.loads(chain.invoke({"advice": advice}))
        return [food.lower() for food in foods if isinstance(food, str)]
    except:
        return []

def list_food_supplier(supplier_data: dict, food_image: Optional[bytes] = None) -> dict:
    if not supabase:
        st.warning("Cannot list supplier without database connection")
        return {}
        
    try:
        supplier_data["timestamp"] = datetime.now().isoformat()
        supplier_data["status"] = "available"
        
        if "available_until" in supplier_data:
            available_until = supplier_data["available_until"]
            if hasattr(available_until, 'strftime'):
                supplier_data["available_until"] = datetime.combine(
                    available_until, 
                    datetime.min.time()
                ).isoformat()
        
        if food_image:
            supplier_data["image"] = base64.b64encode(food_image.getvalue()).decode('utf-8')
        
        result = supabase.table("suppliers").insert(supplier_data).execute()
        if result.data:
            supplier_data["id"] = result.data[0]["id"]
            
            # Track supplier action
            if 'user_id' in st.session_state:
                track_user_action(
                    st.session_state.user_id,
                    "food_listing",
                    quantity=1,
                    location=supplier_data.get("location", "Unknown")
                )
            
            return supplier_data
        return {}
    except Exception as e:
        st.warning(f"Failed to list food supplier: {str(e)}")
        return {}

def place_order(order_data: dict) -> dict:
    if not supabase:
        st.warning("Cannot place order without database connection")
        return {}
        
    try:
        order_data["timestamp"] = datetime.now().isoformat()
        order_data["status"] = "pending"
        
        try:
            result = supabase.table("delivery_partners").select("*").eq("available", True).eq("location", order_data["location"]).execute()
            available_partners = result.data
        except:
            available_partners = []
        
        if available_partners:
            partner = min(available_partners, key=lambda x: (
                0 if x["capacity"] == "Large" else 
                1 if x["capacity"] == "Medium" else 2
            ))
            
            order_data.update({
                "delivery_partner_id": partner["id"],
                "delivery_partner_name": partner["name"],
                "delivery_partner_contact": partner["contact"],
                "status": "assigned",
                "assigned_at": datetime.now().isoformat()
            })
            
            try:
                supabase.table("delivery_partners").update({"available": False}).eq("id", partner["id"]).execute()
            except:
                pass
            
        try:
            result = supabase.table("orders").insert(order_data).execute()
            if result.data:
                order_data["id"] = result.data[0]["id"]
                
                # Track impact for both supplier and receiver
                if 'user_id' in st.session_state:
                    became_champion = track_user_action(
                        st.session_state.user_id,
                        "food_donation",
                        quantity=1,
                        location=order_data.get("location", "Unknown")
                    )
                    if became_champion:
                        st.balloons()
                        st.success("🎉 Congratulations! You've earned Local Champion status!")
                
                try:
                    supplier_msg = (
                        f"New Order #{order_data['id']}\n"
                        f"Item: {order_data['food_item']}\n"
                        f"Quantity: {order_data['quantity']}\n"
                        f"From: {order_data['receiver_name']}\n"
                        f"Delivery Partner: {order_data.get('delivery_partner_name', 'to be assigned')}\n"
                        f"Pickup Time: {order_data['pickup_time']}\n"
                        f"Location: {order_data['location']}\n\n"
                        f"Thank you for using FoodConnect!"
                    )
                    
                    receiver_msg = (
                        f"Order Confirmed #{order_data['id']}\n"
                        f"Item: {order_data['food_item']}\n"
                        f"Quantity: {order_data['quantity']}\n"
                        f"Supplier: {order_data['supplier_name']}\n"
                        f"Estimated Delivery: {'Within 2 hours' if order_data.get('delivery_partner_name') else 'Pending assignment'}\n"
                        f"Delivery Partner: {order_data.get('delivery_partner_name', 'to be assigned')}\n\n"
                        f"Thank you for using FoodConnect!"
                    )
                    
                    send_whatsapp_message(order_data["supplier_contact"], supplier_msg)
                    
                    receiver_contact = order_data.get("receiver_contact") or order_data.get("receiver_phone")
                    if receiver_contact:
                        send_whatsapp_message(receiver_contact, receiver_msg)
                except:
                    pass
                
                return order_data
        except Exception as e:
            st.warning(f"Order creation failed: {str(e)}")
            
        return {}
    except Exception as e:
        st.warning(f"Failed to place order: {str(e)}")
        return {}

class NutritionState(TypedDict):
    user_data: dict
    nutrition_advice: Optional[str]
    recommended_suppliers: Optional[List[dict]]
    local_suppliers: Optional[List[dict]]

def analyze_user_data(state: NutritionState) -> NutritionState:
    user_data = state['user_data']
    advice = generate_nutrition_advice(user_data)
    
    # Track nutrition advice action
    if 'user_id' in st.session_state:
        track_user_action(
            st.session_state.user_id,
            "nutrition_advice",
            location=user_data.get("location", "Unknown")
        )
    
    return {"nutrition_advice": advice}

def match_with_suppliers(state: NutritionState) -> NutritionState:
    advice = state['nutrition_advice']
    food_items = extract_food_items(advice)
    location = state['user_data'].get('location', 'Downtown')
    
    db_suppliers = []
    if supabase:
        try:
            for item in food_items:
                result = supabase.table("suppliers").select("*").ilike("food_item", f"%{item}%").eq("location", location).eq("status", "available").limit(5).execute()
                db_suppliers.extend(result.data if result.data else [])
        except:
            pass
    
    local_suppliers = find_local_suppliers(food_items, location)
    
    return {
        "recommended_suppliers": db_suppliers,
        "local_suppliers": local_suppliers
    }

nutrition_workflow = StateGraph(NutritionState)
nutrition_workflow.add_node("analyze_data", analyze_user_data)
nutrition_workflow.add_node("match_suppliers", match_with_suppliers)
nutrition_workflow.add_edge("analyze_data", "match_suppliers")
nutrition_workflow.add_edge("match_suppliers", END)
nutrition_workflow.set_entry_point("analyze_data")
nutrition_agent = nutrition_workflow.compile()

def show_auth():
    if 'user_id' not in st.session_state:
        st.session_state.user_id = None
    
    # Create a container in the top right corner
    auth_container = st.empty()
    
    if st.session_state.user_id is None:
        # Show signin/signup button
        with auth_container:
            if st.button("Sign In / Sign Up", key="auth_button"):
                st.session_state.show_auth_modal = True
        
        # Authentication modal
        if st.session_state.get('show_auth_modal', False):
            with st.expander("Authentication", expanded=True):
                auth_tab = st.radio("Choose option:", ["Login", "Register"], horizontal=True, key="auth_tab")
                
                if auth_tab == "Login":
                    with st.form("login_form"):
                        username = st.text_input("Username")
                        password = st.text_input("Password", type="password")
                        login_button = st.form_submit_button("Login")
                        
                        if login_button:
                            user_id, message = authenticate_user(username, password)
                            if user_id:
                                st.session_state.user_id = user_id
                                st.session_state.show_auth_modal = False
                                st.success(message)
                                st.rerun()
                            else:
                                st.error(message)
                else:
                    with st.form("register_form"):
                        username = st.text_input("Username")
                        email = st.text_input("Email")
                        password = st.text_input("Password", type="password")
                        confirm_password = st.text_input("Confirm Password", type="password")
                        location = st.text_input("Your Location (City/Area)")
                        register_button = st.form_submit_button("Register")
                        
                        if register_button:
                            if password != confirm_password:
                                st.error("Passwords don't match!")
                            else:
                                success, message = create_user(username, password, email, location)
                                if success:
                                    st.session_state.show_auth_modal = False
                                    st.success(message)
                                else:
                                    st.error(message)
                
                if st.button("Close"):
                    st.session_state.show_auth_modal = False
                    st.rerun()
    else:
        # Show username and logout option
        user = users_collection.find_one({"user_id": st.session_state.user_id})
        if user:
            with auth_container:
                # Use columns to create a dropdown effect
                col1, col2 = st.columns([4, 1])
                with col1:
                    st.markdown(f"👤 **{user['username']}**")
                with col2:
                    if st.button("Logout", key="logout_button"):
                        st.session_state.user_id = None
                        st.rerun()
        
        # Leaderboard button - moved to main content area
        if st.button("🏆 View Leaderboard", key="leaderboard_button"):
            st.session_state.current_page = "leaderboard"
            st.rerun()

auth_css = """
<style>
    div[data-testid="stExpander"] div[role="button"] p {
        font-size: 1.2rem;
        font-weight: bold;
    }
    div.stButton > button:first-child {
        border-radius: 20px;
        padding: 0.5rem 1rem;
    }
    div.stButton > button:first-child:hover {
        background-color: #f0f2f6;
    }
</style>
"""

def main():
    # Inject CSS
    st.markdown(auth_css, unsafe_allow_html=True)
    
    st.title("FoodConnect AI")
    st.markdown("""
    **Personalized Nutrition & Surplus Food Redistribution Platform**
    - Get AI-powered nutrition advice from certified professionals
    - Connect with local suppliers for healthy ingredients
    - Redistribute surplus food to those in need
    """)

    # Initialize session state for page navigation
    if 'current_page' not in st.session_state:
        st.session_state.current_page = "main"

    # Show authentication at the top
    show_auth()

    if st.session_state.current_page == "leaderboard":
        # This would be handled by the leaderboard.py file
        # st.warning("Leaderboard is not available in this view. Please run leaderboard.py separately.")
        if st.button("← Back to Main App"):
            st.session_state.current_page = "main"
            st.rerun()
    else:
        # Your existing tab structure
        tab1, tab2, tab3, tab4, tab5 = st.tabs([
            "Nutrition Advisor", 
            "Supplier Marketplace", 
            "Receiver Marketplace",
            "Local Suppliers",
            "🏆 Impact Tracker" 
        ])

        with tab1:
            st.header("Personalized Nutrition Advisor")
            
            with st.form("nutrition_form", clear_on_submit=True):
                col1, col2 = st.columns(2)
                
                with col1:
                    st.subheader("Personal Information")
                    age = st.number_input("Age", min_value=1, max_value=120, value=30)
                    gender = st.selectbox("Gender", ["Male", "Female", "Other"])
                    weight = st.number_input("Weight (kg)", min_value=30, max_value=200, value=70)
                    height = st.number_input("Height (cm)", min_value=100, max_value=250, value=170)
                    location = st.text_input("Your Location (City/Area)", value="Downtown")
                    
                with col2:
                    st.subheader("Health & Preferences")
                    activity_level = st.selectbox("Activity Level", 
                        ["Sedentary", "Lightly Active", "Moderately Active", "Very Active", "Extremely Active"])
                    dietary_preferences = st.multiselect("Dietary Preferences", 
                        ["Vegetarian", "Vegan", "Gluten-Free", "Dairy-Free", "Keto", "Paleo"])
                    health_conditions = st.text_input("Health Conditions (comma separated)", 
                        value="None", help="E.g. Diabetes, Hypertension")
                    goals = st.selectbox("Primary Goal", 
                        ["Weight Loss", "Weight Gain", "Maintenance", "Muscle Building", "Improved Energy"])
                
                submitted = st.form_submit_button("Get Nutrition Advice")
                
                if submitted:
                    user_data = {
                        "age": age,
                        "gender": gender,
                        "weight": weight,
                        "height": height,
                        "activity_level": activity_level,
                        "dietary_preferences": ", ".join(dietary_preferences) if dietary_preferences else "None",
                        "health_conditions": health_conditions,
                        "goals": goals,
                        "location": location
                    }
                    
                    with st.spinner("Generating personalized nutrition advice..."):
                        try:
                            result = nutrition_agent.invoke({"user_data": user_data})
                            if supabase:
                                try:
                                    supabase.table("nutrition_data").insert({
                                        "timestamp": datetime.now().isoformat(),
                                        "user_data": user_data,
                                        "advice": result['nutrition_advice'],
                                        "suppliers": result.get('recommended_suppliers', []),
                                        "local_suppliers": result.get('local_suppliers', [])
                                    }).execute()
                                except Exception as e:
                                    st.warning(f"Failed to save nutrition data: {str(e)}")
                            st.success("Nutrition advice generated successfully!")
                            st.markdown(result['nutrition_advice'])
                            
                            if result.get('recommended_suppliers'):
                                st.subheader("Recommended Local Suppliers (Our Platform)")
                                suppliers_df = pd.DataFrame(result['recommended_suppliers'])
                                st.dataframe(suppliers_df[['supplier_name', 'business_name', 'food_item', 'location', 'contact']])
                            
                            if result.get('local_suppliers'):
                                st.subheader("Local Organic Suppliers")
                                for supplier in result['local_suppliers']:
                                    with st.expander(f"{supplier['name']} - {supplier.get('address', '')}"):
                                        st.write(f"Address: {supplier.get('address')}")
                                        st.write(f"Phone: {supplier.get('phone', 'Not available')}")
                                        st.write(f"Recommended For: {', '.join(supplier['food_items'])}")
                        except Exception as e:
                            st.error(f"Failed to generate advice: {str(e)}")

        with tab4:
            st.header("Local Organic Suppliers")
            st.markdown("Discover organic food suppliers near you based on your nutrition plan")
            
            try:
                if supabase:
                    latest_nutrition = supabase.table("nutrition_data").select("*").order("timestamp", desc=True).limit(1).execute()
                    if latest_nutrition.data and latest_nutrition.data[0].get('local_suppliers'):
                        st.subheader("Local Organic Suppliers")
                        for supplier in latest_nutrition.data[0]['local_suppliers']:
                            with st.expander(f"{supplier['name']} - {supplier.get('address', '')}"):
                                st.write(f"Address: {supplier.get('address')}")
                                st.write(f"Phone: {supplier.get('phone', 'Not available')}")
                                st.write(f"Recommended For: {', '.join(supplier['food_items'])}")
                    else:
                        st.info("No local suppliers found. Try getting nutrition advice first.")
                else:
                    st.info("Database connection required to view local suppliers")
            except Exception as e:
                st.warning(f"Failed to display local suppliers: {str(e)}")

        with tab2:
            st.header("Supplier Marketplace")
            st.markdown("List your surplus food items for NGOs and old age homes to request")
            
            with st.expander("List Your Surplus Food", expanded=False):
                with st.form("supplier_form", clear_on_submit=True):
                    col1, col2 = st.columns(2)
                    
                    with col1:
                        supplier_name = st.text_input("Your Name *", key="sup_name", help="Required field")
                        business_name = st.text_input("Business Name (if applicable)", key="sup_biz")
                        food_item = st.text_input("Food Item *", key="sup_item", help="Required field")
                        quantity = st.text_input("Amount Available *", help="E.g., 5 kg, 10 plates, 3 boxes", key="sup_qty")
                        location = st.text_input("Location (Address/Area) *", key="sup_loc", help="Required field")
                        
                    with col2:
                        contact = st.text_input("Contact Number (with country code) *", 
                                              key="sup_contact", 
                                              help="Required field - include country code (e.g., +1 for US)")
                        available_until = st.date_input("Available Until *", 
                            min_value=datetime.today().date(), 
                            key="sup_until",
                            help="Required field")
                        pickup_time = st.time_input("Preferred Pickup Time *", 
                            value=datetime.strptime("12:00", "%H:%M").time(),
                            key="sup_time",
                            help="Required field")
                        food_image = st.file_uploader("Upload Image of Food Item", 
                            type=["jpg", "png", "jpeg"], key="sup_img")
                        
                        # Get receivers list safely
                        receivers = []
                        if supabase:
                            try:
                                receivers = [r['name'] for r in supabase.table("receivers").select("*").execute().data]
                            except:
                                pass
                        
                        receivers = st.multiselect("Preferred Receivers (optional)", 
                            receivers,
                            help="Select organizations you'd like to donate to",
                            key="sup_recv")
                    
                    submit_button = st.form_submit_button("List Food Item")
                    
                    if submit_button:
                        if not all([supplier_name, food_item, quantity, location, contact]):
                            st.error("Please fill in all required fields (marked with *)")
                        else:
                            supplier_data = {
                                "supplier_name": supplier_name,
                                "business_name": business_name,
                                "food_item": food_item,
                                "quantity": quantity,
                                "location": location,
                                "contact": contact,
                                "available_until": datetime.combine(available_until, datetime.min.time()).isoformat(),
                                "pickup_time": pickup_time.strftime("%H:%M"),
                                "preferred_receivers": receivers,
                                "status": "available"
                            }
                            
                            with st.spinner("Listing your food item..."):
                                supplier = list_food_supplier(supplier_data, food_image)
                                if supplier:
                                    st.success(f"Successfully listed {food_item}! NGOs will now be able to see and request your donation.")
            
            st.subheader("Currently Listed Food Items")
            if supabase:
                try:
                    suppliers = supabase.table("suppliers").select("*").eq("status", "available").order("timestamp", desc=True).execute().data
                    if suppliers:
                        for supplier in suppliers:
                            with st.expander(f"{supplier['food_item']} - {supplier.get('business_name', supplier['supplier_name'])}"):
                                col1, col2 = st.columns([1, 2])
                                
                                with col1:
                                    if supplier.get('image'):
                                        try:
                                            img_bytes = base64.b64decode(supplier['image'])
                                            st.image(Image.open(io.BytesIO(img_bytes)), 
                                                    caption=supplier['food_item'], width=200)
                                        except:
                                            st.image(Image.new('RGB', (200, 200), color='gray'), 
                                                    caption="Image not available", width=200)
                                    else:
                                        st.image(Image.new('RGB', (200, 200), color='gray'), 
                                                caption="No image provided", width=200)
                                
                                with col2:
                                    st.write(f"Supplier: {supplier['supplier_name']}")
                                    if supplier.get('business_name'):
                                        st.write(f"Business: {supplier['business_name']}")
                                    st.write(f"Quantity Available: {supplier['quantity']}")
                                    st.write(f"Location: {supplier['location']}")
                                    try:
                                        available_date = datetime.fromisoformat(supplier['available_until']).date() if 'available_until' in supplier else None
                                        st.write(f"Available Until: {available_date.strftime('%Y-%m-%d') if available_date else 'Not specified'}")
                                    except:
                                        st.write(f"Available Until: Not specified")
                                    st.write(f"Contact: {supplier['contact']}")
                    else:
                        st.info("No food items listed yet. Be the first to list your surplus food!")
                except Exception as e:
                    st.warning(f"Failed to load suppliers: {str(e)}")
            else:
                st.warning("Database connection required to view suppliers")

        with tab3:
            st.header("Receiver Marketplace")
            st.markdown("Browse available surplus food from local suppliers")
            
            if not supabase:
                st.warning("Database connection required to view receiver marketplace")
            else:
                try:
                    # Get unique locations safely
                    locations = ["All"]
                    try:
                        locations.extend(list(set(s['location'] for s in supabase.table("suppliers").select("location").execute().data)))
                    except:
                        pass
                        
                    location_filter = st.selectbox("Filter by Location", locations)
                    
                    suppliers = []
                    try:
                        suppliers = supabase.table("suppliers").select("*").eq("status", "available").execute().data
                    except:
                        pass
                        
                    if location_filter != "All":
                        suppliers = [s for s in suppliers if s['location'] == location_filter]
                    
                    if suppliers:
                        for supplier in suppliers:
                            with st.expander(f"{supplier['food_item']} - {supplier.get('business_name', supplier['supplier_name'])}"):
                                col1, col2 = st.columns([1, 2])
                                
                                with col1:
                                    if supplier.get('image'):
                                        try:
                                            img_bytes = base64.b64decode(supplier['image'])
                                            st.image(Image.open(io.BytesIO(img_bytes)), 
                                                    caption=supplier['food_item'], width=200)
                                        except:
                                            st.image(Image.new('RGB', (200, 200), color='gray'), 
                                                    caption="Image not available", width=200)
                                    else:
                                        st.image(Image.new('RGB', (200, 200), color='gray'), 
                                                caption="No image provided", width=200)
                                
                                with col2:
                                    st.write(f"Supplier: {supplier['supplier_name']}")
                                    if supplier.get('business_name'):
                                        st.write(f"Business: {supplier['business_name']}")
                                    st.write(f"Quantity Available: {supplier['quantity']}")
                                    st.write(f"Location: {supplier['location']}")
                                    try:
                                        available_date = datetime.fromisoformat(supplier['available_until']).date() if 'available_until' in supplier else None
                                        st.write(f"Available Until: {available_date.strftime('%Y-%m-%d') if available_date else 'Not specified'}")
                                    except:
                                        st.write(f"Available Until: Not specified")
                                    st.write(f"Contact: {supplier['contact']}")
                                    
                                    with st.form(key=f"order_form_{supplier['id']}"):
                                        # Get receivers list safely
                                        receivers = []
                                        try:
                                            receivers = [r['name'] for r in supabase.table("receivers").select("*").execute().data]
                                        except:
                                            pass
                                            
                                        receiver = st.selectbox("Your Organization *", 
                                            receivers,
                                            key=f"receiver_{supplier['id']}",
                                            help="Required field")
                                        quantity = st.text_input("Quantity Needed *", 
                                            key=f"quantity_{supplier['id']}",
                                            help=f"Available: {supplier['quantity']} (Required field)")
                                        contact = st.text_input("Contact Number *", 
                                            key=f"contact_{supplier['id']}",
                                            help="Required field - include country code (e.g., +1 for US)")
                                        notes = st.text_area("Special Instructions", 
                                            key=f"notes_{supplier['id']}")
                                        
                                        submitted = st.form_submit_button("Request Food")
                                        
                                        if submitted:
                                            if not all([receiver, quantity, contact]):
                                                st.error("Please fill in all required fields (marked with *)")
                                            else:
                                                try:
                                                    receiver_data = None
                                                    try:
                                                        receiver_data = supabase.table("receivers").select("*").eq("name", receiver).limit(1).execute().data[0]
                                                    except:
                                                        st.error("Failed to fetch receiver details")
                                                        
                                                        
                                                    order_data = {
                                                        "supplier_id": supplier['id'],
                                                        "supplier_name": supplier['supplier_name'],
                                                        "supplier_contact": supplier['contact'],
                                                        "business_name": supplier.get('business_name'),
                                                        "food_item": supplier['food_item'],
                                                        "quantity": quantity,
                                                        "receiver_id": receiver_data['id'],
                                                        "receiver_name": receiver_data['name'],
                                                        "receiver_contact": contact,
                                                        "receiver_location": receiver_data['location'],
                                                        "location": supplier['location'],
                                                        "notes": notes,
                                                        "pickup_time": supplier['pickup_time']
                                                    }
                                                    
                                                    with st.spinner("Processing your request..."):
                                                        order = place_order(order_data)
                                                        
                                                        if order:
                                                            if order.get('status') == 'assigned':
                                                                st.success("Order placed successfully! Delivery partner assigned.")
                                                                st.json({
                                                                    "Order ID": str(order['id']),
                                                                    "Status": "Assigned",
                                                                    "Delivery Partner": order.get('delivery_partner_name', 'None'),
                                                                    "Contact": order.get('delivery_partner_contact', 'None'),
                                                                    "Estimated Delivery": "Within 2 hours" if order.get('delivery_partner_name') else "Pending assignment"
                                                                })
                                                            else:
                                                                st.warning("Order received but no delivery partner available yet. We'll notify you when one is assigned.")
                                                except Exception as e:
                                                    st.error(f"Failed to place order: {str(e)}")
                    else:
                        st.info("No surplus food available at the moment. Please check back later.")
                except Exception as e:
                    st.error(f"Failed to load receiver marketplace: {str(e)}")

        with tab5:
            if 'user_id' not in st.session_state or not st.session_state.user_id:
                st.warning("Please login to view your impact tracker")
            else:
                user = users_collection.find_one({"user_id": st.session_state.user_id})
                if user:
                    # Personal Impact Section
                    st.header(f"🌟 {user['username']}'s Impact Tracker")
                    
                    # Calculate impact score
                    impact_score = calculate_impact_score(st.session_state.user_id)
                    
                    col1, col2 = st.columns(2)
                    with col1:
                        st.metric("Your Impact Score", f"{impact_score} pts")
                        
                        # Progress to next level
                        next_level = 100 if impact_score < 100 else 250 if impact_score < 250 else 500
                        progress = min(impact_score / next_level, 1.0)
                        
                        st.progress(progress)
                        st.caption(f"Progress to next level: {int(progress*100)}% ({next_level} pts)")
                        
                        # Badges
                        badges = user.get('badges', [])
                        if badges:
                            st.subheader("Your Badges")
                            for badge in badges:
                                st.markdown(f"🏅 **{badge}**")
                        else:
                            st.info("Earn badges by increasing your impact score!")
                        
                        # Champion status
                        if user.get('is_champion', False):
                            st.success("🌟 You are a Local Champion!")
                            st.markdown("As a Local Champion, you can:")
                            st.markdown("- Coordinate local food distribution")
                            st.markdown("- Recruit volunteers in your area")
                            st.markdown("- Receive early notifications about large donations")
                    
                    with col2:
                        # Recent activity
                        st.subheader("Recent Activity")
                        activities = list(impact_collection.find(
                            {"user_id": st.session_state.user_id}
                        ).sort("timestamp", -1).limit(5))
                        
                        if activities:
                            for act in activities:
                                st.markdown(f"**{act['action_type'].replace('_', ' ').title()}**")
                                st.caption(f"{act['timestamp'].strftime('%Y-%m-%d %H:%M')} | {act.get('location', '')}")
                                st.write(f"Impact: +{act['quantity'] * (5 if act['action_type'] == 'food_donation' else 2)} pts")
                                st.divider()
                        else:
                            st.info("No recent activity yet")
                    
                    # Impact breakdown
                    st.subheader("Your Impact Breakdown")
                    actions = list(impact_collection.find({"user_id": st.session_state.user_id}))
                    if actions:
                        action_types = {}
                        for act in actions:
                            if act['action_type'] not in action_types:
                                action_types[act['action_type']] = 0
                            action_types[act['action_type']] += act['quantity']
                        
                        impact_df = pd.DataFrame({
                            "Action": [k.replace('_', ' ').title() for k in action_types.keys()],
                            "Total": action_types.values()
                        })
                        
                        st.bar_chart(impact_df.set_index("Action"))
                        
                        # Calculate environmental impact
                        food_donated = action_types.get('food_donation', 0)
                        co2_saved = food_donated * 0.5  # 0.5kg CO2 per meal
                        meals_provided = food_donated
                        
                        st.metric("Estimated Meals Provided", meals_provided)
                        st.metric("Estimated CO₂ Saved", f"{co2_saved} kg")
                    else:
                        st.info("Complete actions to see your impact breakdown")
                    
                    # Community Leaderboard Section
                    st.header("🏆 Community Leaderboard")

    # Get all users from database with their calculated impact scores
                    all_users = []
                    for user in users_collection.find({}, {"username": 1, "location": 1, "_id": 1}):
                        user_id = user['_id']
                        impact_score = calculate_impact_score(user_id)
                        
                        # Automatically determine champion status (100+ points)
                        is_champion = impact_score >= 100
                        
                        all_users.append({
                            "username": user["username"],
                            "impact_score": impact_score,
                            "location": user.get("location", "Unknown"),
                            "is_champion": is_champion,  # Set based on score, not database
                            "_id": user_id
                        })

                    # If no real users, create demo data
                    if not all_users:
                        demo_users = [
                            {"username": "EcoWarrior", "impact_score": 245, "location": "Downtown", "is_champion": True},
                            {"username": "GreenHero", "impact_score": 180, "location": "Uptown", "is_champion": True},
                            {"username": "FoodSavior", "impact_score": 132, "location": "Midtown", "is_champion": True},
                            {"username": "HealthNut", "impact_score": 98, "location": "Eastside", "is_champion": False},
                            {"username": "CommunityStar", "impact_score": 75, "location": "Westside", "is_champion": False},
                        ]
                        all_users.extend(demo_users)

                    # Create DataFrame and sort by impact_score (descending)
                    leaderboard_df = pd.DataFrame(all_users).sort_values("impact_score", ascending=False)

                    # Display top 10 users with enhanced styling
                    st.subheader("Top Contributors")
                    top_10 = leaderboard_df[['username', 'impact_score', 'location', 'is_champion']].head(10).reset_index(drop=True)
                    top_10.index = top_10.index + 1  # Start ranking from 1

                    def style_leaderboard(row):
                        styles = [''] * len(row)
                        if row.name == 1:  # Gold for 1st place
                            styles = ['background-color: #FFD700; font-weight: bold'] * len(row)
                        elif row.name == 2:  # Silver for 2nd place
                            styles = ['background-color: #C0C0C0; font-weight: bold'] * len(row)
                        elif row.name == 3:  # Bronze for 3rd place
                            styles = ['background-color: #CD7F32; font-weight: bold'] * len(row)
                        elif row['username'] == user.get('username', ''):
                            styles = ['background-color: #90EE90'] * len(row)  # Highlight current user
                        return styles

                    st.dataframe(
                        top_10.style.apply(style_leaderboard, axis=1),
                        column_config={
                            "username": st.column_config.TextColumn("User", width="medium"),
                            "impact_score": st.column_config.NumberColumn(
                                "Impact Score",
                                format="%d pts",
                                width="small",
                                help="Higher scores mean greater community impact"
                            ),
                            "location": st.column_config.TextColumn("Location", width="small"),
                            "is_champion": st.column_config.CheckboxColumn(
                                "Champion",
                                help="Awarded for 100+ impact points",
                                width="small"
                            )
                        },
                        use_container_width=True,
                        height=(10 * 35 + 3)  # 10 rows * 35px + header
                    )

                    # Enhanced statistics display
                    st.subheader("Community Statistics")
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        avg_score = leaderboard_df['impact_score'].mean()
                        st.metric("Average Score", f"{avg_score:.0f} pts", 
                                delta=f"{(avg_score-100):+.0f} vs goal" if avg_score > 0 else "")
                    with col2:
                        median_score = leaderboard_df['impact_score'].median()
                        st.metric("Median Score", f"{median_score:.0f} pts")
                    with col3:
                        max_score = leaderboard_df['impact_score'].max()
                        st.metric("Highest Score", f"{max_score:.0f} pts", 
                                delta="🌟 Top Contributor!" if max_score > 200 else "")

                    # Enhanced user position display
                    if 'username' in user:
                        user_position = leaderboard_df.index[leaderboard_df['username'] == user['username']][0] + 1
                        position_emoji = "🥇" if user_position == 1 else "🥈" if user_position == 2 else "🥉" if user_position == 3 else "🔹"
                        st.write(f"{position_emoji} Your position: **#{user_position}** out of {len(leaderboard_df)} users")
                        if user_position > 10:
                            st.write(f"Keep going! You're **{leaderboard_df.iloc[user_position-1]['impact_score'] - leaderboard_df.iloc[9]['impact_score']} pts** away from the top 10!")

                    # Visualizations
                    st.subheader("Community Insights")
                    tab1, tab3 = st.tabs(["Score Distribution", "Activity Trends"])

                    with tab1:
                        # Enhanced score distribution chart
                        st.write("### Impact Score Distribution")
                        fig, ax = plt.subplots(figsize=(8, 4))
                        sns.histplot(leaderboard_df['impact_score'], bins=10, color='#2E86AB', kde=True)
                        ax.set_xlabel('Impact Score')
                        ax.set_ylabel('Number of Users')
                        ax.axvline(x=100, color='red', linestyle='--', label='Champion Threshold')
                        ax.legend()
                        st.pyplot(fig)
                        
                        # Add benchmark lines
                        st.write("**Score Benchmarks:**")
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.write("🥉 Bronze: 50+ pts")
                        with col2:
                            st.write("🥈 Silver: 100+ pts")
                        with col3:
                            st.write("🥇 Gold: 200+ pts")

                    with tab3:
                        # Enhanced activity trends
                        st.write("### Community Activity Timeline")
                        
                        # Generate more realistic simulated data
                        dates = pd.date_range(end=datetime.today(), periods=30).date
                        base_donations = np.random.poisson(15, size=30)
                        base_volunteers = np.random.poisson(5, size=30)
                        base_users = np.random.poisson(3, size=30)
                        
                        # Add weekly spikes
                        for i in range(0, 30, 7):
                            base_donations[i] += 10
                            base_volunteers[i] += 5
                        
                        daily_activity = pd.DataFrame({
                            'date': dates,
                            'Food Donations': base_donations.cumsum(),
                            'Volunteer Hours': base_volunteers.cumsum(),
                            'New Members': base_users.cumsum()
                        }).set_index('date')
                        
                        st.area_chart(daily_activity)
                        
                        # Last 7 days metrics
                        st.write("**Recent Activity (Last 7 Days)**")
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.metric("Food Donations", 
                                    daily_activity['Food Donations'].iloc[-1] - daily_activity['Food Donations'].iloc[-8],
                                    delta="+10% from last week")
                        with col2:
                            st.metric("Volunteer Hours", 
                                    daily_activity['Volunteer Hours'].iloc[-1] - daily_activity['Volunteer Hours'].iloc[-8],
                                    delta="+5% from last week")
                        with col3:
                            st.metric("New Members", 
                                    daily_activity['New Members'].iloc[-1] - daily_activity['New Members'].iloc[-8],
                                    delta="+3% from last week")

if __name__ == "__main__":
    main()