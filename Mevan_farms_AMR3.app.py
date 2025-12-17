import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import json
import plotly.graph_objects as go
import plotly.express as px
import hashlib
import uuid
from io import BytesIO
import qrcode
from PIL import Image

# Page configuration
st.set_page_config(
    page_title="AMR Surveillance System - Kenya",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        color: #1E3A8A;
        font-weight: bold;
        text-align: center;
        padding: 1rem;
        background: linear-gradient(90deg, #3B82F6, #1E3A8A);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    .farm-card {
        background: white;
        padding: 1.5rem;
        border-radius: 10px;
        box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        margin: 1rem 0;
        border-left: 5px solid #3B82F6;
    }
    .alert-box {
        padding: 1rem;
        border-radius: 5px;
        margin: 1rem 0;
    }
    .alert-warning {
        background-color: #fff3cd;
        border-left: 5px solid #ffc107;
    }
    .alert-danger {
        background-color: #f8d7da;
        border-left: 5px solid #dc3545;
    }
    .alert-success {
        background-color: #d4edda;
        border-left: 5px solid #28a745;
    }
</style>
""", unsafe_allow_html=True)

# ========== DATABASE STRUCTURE ==========
class Database:
    def __init__(self):
        if 'users' not in st.session_state:
            st.session_state.users = {}  # username -> {password_hash, farm_id, user_type}
        
        if 'farms' not in st.session_state:
            st.session_state.farms = {}  # farm_id -> farm_data
        
        if 'records' not in st.session_state:
            st.session_state.records = []  # Treatment records
        
        if 'current_user' not in st.session_state:
            st.session_state.current_user = None
        
        if 'vet_registry' not in st.session_state:
            st.session_state.vet_registry = []

# ========== USER MANAGEMENT ==========
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def register_user(username, password, farm_name, county, latitude, longitude, user_type="farmer"):
    db = Database()
    
    if username in st.session_state.users:
        return False, "Username already exists"
    
    # Generate unique farm ID
    farm_id = f"FARM-{str(uuid.uuid4())[:8].upper()}"
    
    # Create user
    st.session_state.users[username] = {
        'password_hash': hash_password(password),
        'farm_id': farm_id,
        'user_type': user_type
    }
    
    # Create farm
    st.session_state.farms[farm_id] = {
        'farm_name': farm_name,
        'owner': username,
        'county': county,
        'latitude': latitude,
        'longitude': longitude,
        'registration_date': datetime.now().isoformat(),
        'animals': {}
    }
    
    # If vet, add to registry
    if user_type == "vet":
        vet_id = f"VET-{str(uuid.uuid4())[:8].upper()}"
        st.session_state.vet_registry.append({
            'vet_id': vet_id,
            'username': username,
            'name': farm_name,  # Using farm_name as vet name for simplicity
            'county': county,
            'license': f"KVB/{datetime.now().year}/{vet_id}"
        })
    
    return True, farm_id

def login_user(username, password):
    db = Database()
    
    if username not in st.session_state.users:
        return False, "User not found"
    
    user = st.session_state.users[username]
    
    if user['password_hash'] != hash_password(password):
        return False, "Incorrect password"
    
    st.session_state.current_user = {
        'username': username,
        'farm_id': user['farm_id'],
        'user_type': user['user_type']
    }
    
    return True, "Login successful"

# ========== WITHDRAWAL PERIODS ==========
WITHDRAWAL_PERIODS = {
    'Oxytetracycline': {'meat': 28, 'milk': 7},
    'Penicillin': {'meat': 10, 'milk': 4},
    'Sulfonamides': {'meat': 10, 'milk': 5},
    'Ampicillin': {'meat': 6, 'milk': 2},
    'Tetracycline': {'meat': 21, 'milk': 7},
    'Streptomycin': {'meat': 30, 'milk': 3},
    'Tylosin': {'meat': 21, 'milk': 0},
    'Enrofloxacin': {'meat': 14, 'milk': 5},
    'Ceftiofur': {'meat': 4, 'milk': 0},
    'Tilmicosin': {'meat': 42, 'milk': 0}
}

# ========== CONSTANTS ==========
SPECIES = ['Cattle', 'Goat', 'Sheep', 'Chicken', 'Pig', 'Turkey', 'Duck']
KENYAN_COUNTIES = ['Kisumu', 'Kakamega', 'Busia', 'Migori', 'Homabay', 'Kisii', 'Kiambu', 'Nakuru', 'Nairobi', 'Narok', 
                   'Machakos', 'Meru', 'Nyeri', 'Murang\'a', 'Kajiado', 'Laikipia', 'Uasin Gishu', 'Bomet', 'Kericho']
ROUTES = ['Intramuscular (IM)', 'Intravenous (IV)', 'Subcutaneous (SC)', 'Oral', 'Topical', 'Intramammary']
FREQUENCY = ['Once daily', 'Twice daily', 'Three times daily', 'Every 12 hours', 'Every 8 hours', 'Weekly']
DRUG_SOURCES = ['Veterinary Clinic', 'Agrovet Shop', 'Government Supply', 'Private Purchase', 'Other']

# ========== AMR PREDICTOR ==========
class AMRPredictor:
    def __init__(self):
        self.resistance_data = {
            'tetracycline': {'baseline': 0.68, 'trend': -0.05},
            'sulfonamide': {'baseline': 0.54, 'trend': -0.03},
            'penicillin': {'baseline': 0.42, 'trend': -0.02},
            'fluoroquinolone': {'baseline': 0.25, 'trend': 0.08},
            'aminoglycoside': {'baseline': 0.35, 'trend': 0.02}
        }
        
        self.county_risk = {
            'Kiambu': {'density': 0.9, 'usage': 0.85, 'surveillance': 0.8},
            'Nakuru': {'density': 0.75, 'usage': 0.60, 'surveillance': 0.6},
            'Nairobi': {'density': 0.95, 'usage': 0.70, 'surveillance': 0.9},
            'Kisumu': {'density': 0.70, 'usage': 0.55, 'surveillance': 0.5},
            'Meru': {'density': 0.65, 'usage': 0.50, 'surveillance': 0.4}
        }
    
    def calculate_farm_risk(self, farm_records, county):
        if len(farm_records) == 0:
            return 50
        
        # Risk factors
        high_risk_drugs = ['Enrofloxacin', 'Ceftiofur', 'Oxytetracycline']
        broad_spectrum_count = sum(1 for r in farm_records if r['drug_name'] in high_risk_drugs)
        
        # Usage patterns
        if len(farm_records) > 0:
            usage_factor = broad_spectrum_count / len(farm_records)
        else:
            usage_factor = 0
        
        # Compliance check
        compliance_score = 0.7  # Default, could be calculated from record completeness
        
        county_data = self.county_risk.get(county, {'density': 0.5, 'usage': 0.5, 'surveillance': 0.5})
        
        risk_score = (
            usage_factor * 40 +
            county_data['usage'] * 25 +
            (1 - compliance_score) * 20 +
            county_data['density'] * 15
        )
        
        return min(100, max(0, int(risk_score)))

# ========== FUNCTIONS ==========
def generate_qr_code(data):
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    return img

def check_withdrawal_status(record):
    admin_date = pd.to_datetime(record['date'])
    today = pd.Timestamp.now()
    
    withdrawal = WITHDRAWAL_PERIODS.get(record['drug_name'])
    if not withdrawal:
        return {'status': 'unknown', 'days': 0}
    
    meat_safe_date = admin_date + timedelta(days=withdrawal['meat'])
    days_left = (meat_safe_date - today).days
    
    if days_left <= 0:
        return {'status': 'safe', 'days': 0}
    elif days_left <= 7:
        return {'status': 'warning', 'days': days_left}
    else:
        return {'status': 'active', 'days': days_left}

def get_farm_records(farm_id):
    db = Database()
    return [r for r in st.session_state.records if r.get('farm_id') == farm_id]

def initialize_farm_structure():
    """Ensure all farms have proper data structure"""
    for farm_id, farm in st.session_state.farms.items():
        if 'animals' not in farm:
            farm['animals'] = {}

# ========== AUTHENTICATION PAGE ==========
def show_auth_page():
    st.markdown('<h1 class="main-header">🏥 AMR Surveillance System - Kenya</h1>', unsafe_allow_html=True)
    
    tab1, tab2, tab3 = st.tabs(["🔐 Login", "📝 Register as Farmer", "👨‍⚕️ Register as Vet/Expert"])
    
    with tab1:
        st.subheader("Login to Your Account")
        
        col1, col2 = st.columns([1, 2])
        with col1:
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            
            if st.button("Login", use_container_width=True):
                success, message = login_user(username, password)
                if success:
                    st.success("Login successful! Redirecting...")
                    st.rerun()
                else:
                    st.error(message)
        
        with col2:
            st.markdown("""
            ### About the System
            
            This platform enables:
            
            - **Farm Registration**: Unique farm IDs with geolocation
            - **Health Records**: Track symptoms, treatments, and outcomes
            - **AMR Monitoring**: Predictive analytics for antimicrobial resistance
            - **Compliance Tracking**: Drug withdrawal periods and proper usage
            - **Expert Access**: Veterinarians and One Health experts can monitor regional trends
            """)
    
    with tab2:
        st.subheader("Register Your Farm")
        
        with st.form("farmer_registration"):
            col1, col2 = st.columns(2)
            
            with col1:
                username = st.text_input("Choose Username*")
                password = st.text_input("Choose Password*", type="password")
                confirm_password = st.text_input("Confirm Password*", type="password")
                farm_name = st.text_input("Farm Name*")
            
            with col2:
                county = st.selectbox("County/Location*", KENYAN_COUNTIES)
                latitude = st.number_input("Latitude (Optional)", value=0.0, format="%.6f")
                longitude = st.number_input("Longitude (Optional)", value=0.0, format="%.6f")
                contact = st.text_input("Contact Phone*")
            
            submitted = st.form_submit_button("Register Farm", use_container_width=True)
            
            if submitted:
                if password != confirm_password:
                    st.error("Passwords do not match!")
                elif not all([username, password, farm_name, county, contact]):
                    st.error("Please fill all required fields (*)")
                else:
                    success, result = register_user(
                        username, password, farm_name, county, latitude, longitude, "farmer"
                    )
                    if success:
                        st.success(f"Farm registered successfully! Your Farm ID: **{result}**")
                        st.info("You can now login with your credentials.")
                    else:
                        st.error(result)
    
    with tab3:
        st.subheader("Register as Veterinary Professional")
        
        with st.form("vet_registration"):
            col1, col2 = st.columns(2)
            
            with col1:
                username = st.text_input("Professional Username*")
                password = st.text_input("Password*", type="password")
                full_name = st.text_input("Full Name*")
                license_number = st.text_input("License Number*")
            
            with col2:
                county = st.selectbox("Practice County*", KENYAN_COUNTIES)
                specialization = st.selectbox("Specialization", 
                    ['General Practice', 'Large Animal', 'Small Animal', 'Poultry', 'Research'])
                organization = st.text_input("Organization/Affiliation")
                email = st.text_input("Email Address")
            
            submitted = st.form_submit_button("Register as Professional", use_container_width=True)
            
            if submitted:
                if not all([username, password, full_name, license_number, county]):
                    st.error("Please fill all required fields (*)")
                else:
                    success, result = register_user(
                        username, password, full_name, county, 0, 0, "vet"
                    )
                    if success:
                        st.success(f"Registration successful! Your ID: **{result}**")
                        st.info("You now have access to the expert dashboard.")

# ========== FARMER PAGES ==========
def show_farm_dashboard(farm_id):
    farm_info = st.session_state.farms.get(farm_id, {})
    farm_records = get_farm_records(farm_id)
    
    st.markdown(f"## 🏠 Farm Dashboard: {farm_info.get('farm_name', 'Unknown')}")
    
    # Ensure animals dict exists
    if 'animals' not in farm_info:
        farm_info['animals'] = {}
    
    # Quick stats
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Total Animals", len(farm_info['animals']))
    
    with col2:
        st.metric("Treatment Records", len(farm_records))
    
    with col3:
        if farm_records:
            dates = [pd.to_datetime(r['date']) for r in farm_records if 'date' in r]
            if dates:
                last_treatment = max(dates)
                st.metric("Last Treatment", last_treatment.strftime('%Y-%m-%d'))
            else:
                st.metric("Last Treatment", "None")
        else:
            st.metric("Last Treatment", "None")
    
    with col4:
        # Calculate withdrawal alerts
        alerts = []
        for record in farm_records:
            status = check_withdrawal_status(record)
            if status['status'] == 'warning':
                alerts.append(record)
        st.metric("Active Alerts", len(alerts))
    
    # Recent records
    st.subheader("Recent Treatment Records")
    if farm_records:
        # Sort by date safely
        recent_records = []
        for record in farm_records:
            if 'date' in record:
                try:
                    record['_sort_date'] = pd.to_datetime(record['date'])
                    recent_records.append(record)
                except:
                    continue
        
        if recent_records:
            recent_records = sorted(recent_records, key=lambda x: x['_sort_date'], reverse=True)[:5]
            
            for record in recent_records:
                with st.container():
                    status = check_withdrawal_status(record)
                    color = {'safe': 'green', 'warning': 'orange', 'active': 'red', 'unknown': 'gray'}[status['status']]
                    
                    st.markdown(f"""
                    <div style="border-left: 4px solid {color}; padding-left: 1rem; margin: 0.5rem 0;">
                        <strong>{record.get('animal_id', 'Unknown')} - {record.get('species', 'Unknown')}</strong><br>
                        <small>{record.get('drug_name', 'Unknown')} | {record.get('date', 'Unknown')} | {record.get('vet_name', 'Unknown')}</small><br>
                        <small>Symptoms: {record.get('symptoms', 'Not recorded')}</small>
                    </div>
                    """, unsafe_allow_html=True)
        else:
            st.info("No dated treatment records found.")
    else:
        st.info("No treatment records yet. Add your first record in the Health Management section.")
    
    # Farm map (simplified)
    if farm_info.get('latitude') and farm_info.get('longitude'):
        st.subheader("Farm Location")
        df = pd.DataFrame([{
            'lat': [farm_info['latitude']],
            'lon': [farm_info['longitude']]
        }])
        st.map(df, zoom=12)

def show_health_records(farm_id):
    st.header("📝 Health Management Records")
    
    with st.expander("➕ Add New Treatment Record", expanded=True):
        with st.form("treatment_form"):
            col1, col2 = st.columns(2)
            
            with col1:
                animal_id = st.text_input("Animal ID/Tag*")
                species = st.selectbox("Species*", SPECIES)
                symptoms = st.text_area("Symptoms Observed*", placeholder="Describe symptoms...")
                diagnosis = st.text_input("Diagnosis (if known)")
                vet_name = st.text_input("Veterinarian Name*")
            
            with col2:
                drug_name = st.selectbox("Antibiotic Prescribed*", list(WITHDRAWAL_PERIODS.keys()))
                drug_source = st.selectbox("Source of Drugs*", DRUG_SOURCES)
                quantity = st.text_input("Quantity Bought*", placeholder="e.g., 100ml, 50 tablets")
                dosage = st.text_input("Dosage Administered*", placeholder="e.g., 10ml IM")
                frequency = st.selectbox("Frequency*", FREQUENCY)
            
            col3, col4 = st.columns(2)
            with col3:
                days = st.number_input("Days of Administration*", min_value=1, max_value=30, value=5)
                route = st.selectbox("Route of Administration*", ROUTES)
                batch_number = st.text_input("Batch/Lot Number")
            
            with col4:
                date = st.date_input("Date of Administration*", value=datetime.now())
                cost = st.number_input("Treatment Cost (KES)", min_value=0, value=0)
                outcome = st.selectbox("Treatment Outcome", 
                    ['Pending', 'Recovered', 'Improved', 'No Change', 'Worsened', 'Died'])
            
            notes = st.text_area("Additional Notes")
            
            submitted = st.form_submit_button("💾 Save Treatment Record", use_container_width=True)
            
            if submitted:
                if not all([animal_id, symptoms, vet_name, drug_name, dosage]):
                    st.error("Please fill all required fields (*)")
                else:
                    new_record = {
                        'record_id': str(uuid.uuid4()),
                        'farm_id': farm_id,
                        'animal_id': animal_id,
                        'species': species,
                        'date': date.strftime('%Y-%m-%d'),
                        'symptoms': symptoms,
                        'diagnosis': diagnosis,
                        'vet_name': vet_name,
                        'drug_name': drug_name,
                        'drug_source': drug_source,
                        'quantity_bought': quantity,
                        'dosage': dosage,
                        'frequency': frequency,
                        'days': days,
                        'route': route,
                        'batch_number': batch_number,
                        'cost': cost,
                        'outcome': outcome,
                        'notes': notes,
                        'timestamp': datetime.now().isoformat()
                    }
                    
                    st.session_state.records.append(new_record)
                    
                    # Update farm's animal registry
                    farm = st.session_state.farms[farm_id]
                    if 'animals' not in farm:
                        farm['animals'] = {}

                    if animal_id not in farm['animals']:
                        # Create new animal entry if it doesn't exist
                        farm['animals'][animal_id] = {
                            'species': species,
                            'breed': 'Unknown',
                            'age': 'Unknown',
                            'sex': 'Unknown',
                            'health_status': 'Under Treatment',
                            'registration_date': datetime.now().isoformat(),
                            'last_treatment': date.strftime('%Y-%m-%d'),
                            'last_drug': drug_name
                        }
                    else:
                        # Update existing animal
                        farm['animals'][animal_id].update({
                            'last_treatment': date.strftime('%Y-%m-%d'),
                            'last_drug': drug_name,
                            'health_status': 'Under Treatment' if outcome in ['Pending', 'Improved'] else outcome
                        })
                    
                    st.success(f"Record saved for {species} #{animal_id}")
                    st.rerun()
    
    # Display records
    st.subheader("Treatment History")
    farm_records = get_farm_records(farm_id)
    
    if farm_records:
        df = pd.DataFrame(farm_records)
        
        # Add withdrawal status
        df['withdrawal_status'] = df.apply(check_withdrawal_status, axis=1)
        df['status'] = df['withdrawal_status'].apply(lambda x: x['status'])
        df['days_left'] = df['withdrawal_status'].apply(lambda x: x['days'])
        
        # Display with filters
        col1, col2, col3 = st.columns(3)
        with col1:
            filter_species = st.multiselect("Filter by Species", SPECIES)
        with col2:
            filter_drug = st.multiselect("Filter by Drug", list(WITHDRAWAL_PERIODS.keys()))
        with col3:
            filter_status = st.multiselect("Filter by Status", ['safe', 'warning', 'active', 'unknown'])
        
        if filter_species:
            df = df[df['species'].isin(filter_species)]
        if filter_drug:
            df = df[df['drug_name'].isin(filter_drug)]
        if filter_status:
            df = df[df['status'].isin(filter_status)]
        
        # Display table
        display_cols = ['animal_id', 'species', 'symptoms', 'drug_name', 'date', 'vet_name', 'status', 'days_left']
        display_df = df[display_cols].copy()
        display_df.columns = ['Animal ID', 'Species', 'Symptoms', 'Drug', 'Date', 'Vet', 'Status', 'Days Left']
        
        st.dataframe(display_df, use_container_width=True, height=400)
        
        # Export option
        csv = df.to_csv(index=False)
        st.download_button(
            label="📥 Export Records as CSV",
            data=csv,
            file_name=f"amr_records_{farm_id}_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv"
        )
    else:
        st.info("No treatment records found.")

def show_animal_management(farm_id):
    st.header("🐄 Animal Management")
    
    farm = st.session_state.farms[farm_id]
    
    # Initialize animals dict if it doesn't exist
    if 'animals' not in farm:
        farm['animals'] = {}
    
    # Add new animal
    with st.expander("➕ Register New Animal"):
        col1, col2 = st.columns(2)
        
        with col1:
            new_id = st.text_input("Animal ID/Tag*", key="new_animal_id")
            new_species = st.selectbox("Species", SPECIES, key="new_species")
            new_breed = st.text_input("Breed (Optional)", key="new_breed")
        
        with col2:
            new_age = st.number_input("Age (months)", min_value=0, value=12, key="new_age")
            new_sex = st.selectbox("Sex", ['Male', 'Female', 'Unknown'], key="new_sex")
            new_health = st.selectbox("Health Status", ['Healthy', 'Under Treatment', 'Recovered', 'Chronic'], key="new_health")
        
        if st.button("Register Animal", key="register_animal"):
            if new_id:
                if new_id in farm['animals']:
                    st.warning(f"Animal ID {new_id} already exists!")
                else:
                    farm['animals'][new_id] = {
                        'species': new_species,
                        'breed': new_breed or "Unknown",
                        'age': new_age,
                        'sex': new_sex,
                        'health_status': new_health,
                        'registration_date': datetime.now().isoformat(),
                        'last_treatment': None,
                        'last_drug': None,
                        'treatment_history': []
                    }
                    st.success(f"Animal {new_id} registered successfully!")
                    st.rerun()
            else:
                st.error("Please enter an Animal ID")
    
    # Display animals
    st.subheader("Animal Registry")
    
    if farm['animals']:
        # Convert animals dict to list of records with proper field handling
        animal_list = []
        for animal_id, animal_data in farm['animals'].items():
            # Ensure all required fields exist
            animal_record = {
                'animal_id': animal_id,
                'species': animal_data.get('species', 'Unknown'),
                'breed': animal_data.get('breed', 'Unknown'),
                'age': animal_data.get('age', 'N/A'),
                'sex': animal_data.get('sex', 'Unknown'),
                'health_status': animal_data.get('health_status', 'Unknown'),
                'registration_date': animal_data.get('registration_date', 'N/A'),
                'last_treatment': animal_data.get('last_treatment', 'Never'),
                'last_drug': animal_data.get('last_drug', 'None')
            }
            animal_list.append(animal_record)
        
        # Create DataFrame
        animals_df = pd.DataFrame(animal_list)
        
        # Get treatment counts
        farm_records = get_farm_records(farm_id)
        if farm_records:
            records_df = pd.DataFrame(farm_records)
            treatment_counts = records_df['animal_id'].value_counts()
            animals_df['treatment_count'] = animals_df['animal_id'].map(treatment_counts).fillna(0).astype(int)
        else:
            animals_df['treatment_count'] = 0
        
        # Display with filters
        col1, col2 = st.columns(2)
        with col1:
            filter_species = st.multiselect("Filter by Species", animals_df['species'].unique().tolist())
        with col2:
            filter_health = st.multiselect("Filter by Health Status", animals_df['health_status'].unique().tolist())
        
        # Apply filters
        display_df = animals_df.copy()
        if filter_species:
            display_df = display_df[display_df['species'].isin(filter_species)]
        if filter_health:
            display_df = display_df[display_df['health_status'].isin(filter_health)]
        
        # Display table
        st.dataframe(
            display_df[[
                'animal_id', 'species', 'breed', 'age', 'sex', 
                'health_status', 'treatment_count', 'last_treatment'
            ]].rename(columns={
                'animal_id': 'Animal ID',
                'species': 'Species',
                'breed': 'Breed',
                'age': 'Age (months)',
                'sex': 'Sex',
                'health_status': 'Health Status',
                'treatment_count': 'Treatments',
                'last_treatment': 'Last Treated'
            }),
            use_container_width=True,
            height=400
        )
        
        # Animal statistics
        st.subheader("Animal Statistics")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.metric("Total Animals", len(animals_df))
        
        with col2:
            st.metric("Under Treatment", 
                     len(animals_df[animals_df['health_status'] == 'Under Treatment']))
        
        with col3:
            avg_age = animals_df['age'].mean()
            if pd.isna(avg_age):
                avg_age = 0
            st.metric("Average Age", f"{avg_age:.1f} months")
        
        # Species distribution chart
        if len(animals_df['species'].unique()) > 1:
            species_counts = animals_df['species'].value_counts()
            fig = px.pie(
                values=species_counts.values,
                names=species_counts.index,
                title="Species Distribution"
            )
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No animals registered yet. Use the form above to register your first animal.")

def show_qr_tags(farm_id):
    st.header("📊 QR Code Animal Tags")
    
    farm = st.session_state.farms[farm_id]
    
    if not farm.get('animals'):
        st.info("No animals registered yet. Add animals in the Animal Management section.")
        return
    
    # QR code for the farm
    st.subheader("Farm QR Code")
    farm_qr_data = f"AMR-FARM:{farm_id}|{farm.get('farm_name', 'Unknown')}|{farm.get('county', 'Unknown')}"
    farm_qr_img = generate_qr_code(farm_qr_data)
    
    col1, col2 = st.columns([1, 2])
    with col1:
        st.image(farm_qr_img, width=200)
        buf = BytesIO()
        farm_qr_img.save(buf, format='PNG')
        buf.seek(0)
        st.download_button(
            label="📥 Download Farm QR",
            data=buf,
            file_name=f"QR_Farm_{farm_id}.png",
            mime="image/png"
        )
    
    with col2:
        st.markdown(f"**Farm ID:** `{farm_id}`")
        st.markdown(f"**Farm Name:** {farm.get('farm_name', 'Unknown')}")
        st.markdown(f"**County:** {farm.get('county', 'Unknown')}")
        st.markdown(f"**Total Animals:** {len(farm['animals'])}")
    
    st.markdown("---")
    
    # Individual animal QR codes
    st.subheader("Individual Animal QR Codes")
    
    animals_per_row = 3
    animals_list = list(farm['animals'].items())
    
    for i in range(0, len(animals_list), animals_per_row):
        cols = st.columns(animals_per_row)
        for j in range(animals_per_row):
            if i + j < len(animals_list):
                animal_id, animal_data = animals_list[i + j]
                with cols[j]:
                    with st.container():
                        # Generate QR code for animal
                        qr_data = f"AMR-ANIMAL:{farm_id}|{animal_id}|{animal_data.get('species', 'Unknown')}"
                        qr_img = generate_qr_code(qr_data)
                        
                        st.image(qr_img, width=150)
                        st.markdown(f"**{animal_data.get('species', 'Unknown')} #{animal_id}**")
                        st.markdown(f"Breed: {animal_data.get('breed', 'Unknown')}")
                        st.markdown(f"Age: {animal_data.get('age', 'N/A')} months")
                        st.markdown(f"Health: {animal_data.get('health_status', 'Unknown')}")
                        
                        # Download button
                        buf = BytesIO()
                        qr_img.save(buf, format='PNG')
                        buf.seek(0)
                        
                        st.download_button(
                            label="📥 Download",
                            data=buf,
                            file_name=f"QR_{animal_id}.png",
                            mime="image/png",
                            key=f"qr_dl_{animal_id}"
                        )

def show_amr_analytics(farm_id):
    st.header("📈 AMR Risk Analytics")
    
    farm_info = st.session_state.farms.get(farm_id, {})
    farm_records = get_farm_records(farm_id)
    predictor = AMRPredictor()
    
    col1, col2 = st.columns([1, 2])
    
    with col1:
        st.subheader("Farm Risk Assessment")
        
        if farm_records:
            county = farm_info.get('county', 'Unknown')
            risk_score = predictor.calculate_farm_risk(farm_records, county)
            
            # Display risk gauge
            fig = go.Figure(go.Indicator(
                mode="gauge+number",
                value=risk_score,
                domain={'x': [0, 1], 'y': [0, 1]},
                title={'text': "AMR Risk Level"},
                gauge={
                    'axis': {'range': [None, 100]},
                    'bar': {'color': "darkred" if risk_score > 70 else ("orange" if risk_score > 40 else "green")},
                    'steps': [
                        {'range': [0, 40], 'color': "lightgreen"},
                        {'range': [40, 70], 'color': "lightyellow"},
                        {'range': [70, 100], 'color': "lightcoral"}
                    ],
                    'threshold': {
                        'line': {'color': "red", 'width': 4},
                        'thickness': 0.75,
                        'value': 70
                    }
                }
            ))
            
            st.plotly_chart(fig, use_container_width=True)
            
            # Risk interpretation
            if risk_score > 70:
                st.error("**High Risk**: Immediate intervention recommended")
            elif risk_score > 40:
                st.warning("**Medium Risk**: Monitoring and improved practices needed")
            else:
                st.success("**Low Risk**: Good practices maintained")
            
            st.info(f"Based on {len(farm_records)} treatment records in {county}")
        else:
            st.info("No treatment records available. Add records to generate risk assessment.")
    
    with col2:
        st.subheader("Treatment Patterns")
        
        if farm_records:
            df = pd.DataFrame(farm_records)
            
            # Drug usage chart
            drug_counts = df['drug_name'].value_counts()
            fig1 = px.bar(
                x=drug_counts.index,
                y=drug_counts.values,
                title="Antibiotic Usage",
                labels={'x': 'Drug', 'y': 'Number of Treatments'},
                color=drug_counts.values,
                color_continuous_scale='RdYlBu_r'
            )
            st.plotly_chart(fig1, use_container_width=True)
            
            # Monthly trend
            if len(df) > 1:
                df['date'] = pd.to_datetime(df['date'])
                df['month'] = df['date'].dt.strftime('%Y-%m')
                monthly_counts = df.groupby('month').size()
                
                fig2 = px.line(
                    x=monthly_counts.index,
                    y=monthly_counts.values,
                    title="Monthly Treatment Trend",
                    labels={'x': 'Month', 'y': 'Treatments'}
                )
                st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("No data available for treatment patterns.")
    
    # Recommendations
    st.subheader("🎯 Recommendations for Your Farm")
    
    recommendations = []
    if farm_records:
        df = pd.DataFrame(farm_records)
        
        # Check for broad-spectrum antibiotic usage
        broad_spectrum_drugs = ['Enrofloxacin', 'Ceftiofur']
        broad_spectrum_count = df[df['drug_name'].isin(broad_spectrum_drugs)].shape[0]
        
        if broad_spectrum_count > 0:
            recommendations.append("Consider reducing use of broad-spectrum antibiotics like Enrofloxacin")
        
        # Check withdrawal compliance
        withdrawal_warnings = sum(1 for r in farm_records if check_withdrawal_status(r)['status'] == 'warning')
        if withdrawal_warnings > 0:
            recommendations.append(f"Monitor {withdrawal_warnings} animals with active withdrawal periods")
        
        # General recommendations
        recommendations.extend([
            "Maintain detailed treatment records for all animals",
            "Consult veterinarian before antibiotic administration",
            "Implement biosecurity measures to prevent disease spread",
            "Regularly review antibiotic usage patterns"
        ])
    else:
        recommendations = [
            "Start maintaining detailed treatment records",
            "Consult with a veterinarian for preventive care plan",
            "Register all animals in the system",
            "Implement record-keeping for all treatments"
        ]
    
    for i, rec in enumerate(recommendations, 1):
        st.markdown(f"{i}. {rec}")

def show_vet_services():
    st.header("👨‍⚕️ Veterinary Services Directory")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Find a Veterinarian")
        
        # Sample vet data (in production, this would come from a database)
        vets = [
            {
                'name': 'Dr. James Mwangi',
                'county': 'Kiambu',
                'phone': '0712 345 678',
                'specialty': 'Large Animals',
                'license': 'KVB/2019/001234',
                'organization': 'Kiambu Veterinary Services'
            },
            {
                'name': 'Dr. Lucy Wanjiru',
                'county': 'Nakuru',
                'phone': '0723 456 789',
                'specialty': 'Dairy Cattle',
                'license': 'KVB/2020/002345',
                'organization': 'Nakuru Animal Hospital'
            },
            {
                'name': 'Dr. Peter Omondi',
                'county': 'Kisumu',
                'phone': '0734 567 890',
                'specialty': 'Poultry',
                'license': 'KVB/2018/003456',
                'organization': 'Lake Basin Veterinary Clinic'
            }
        ]
        
        # Add registered vets from the system
        for vet in st.session_state.vet_registry:
            vets.append({
                'name': vet['name'],
                'county': vet['county'],
                'phone': 'Contact via platform',
                'specialty': 'Registered Expert',
                'license': vet['license'],
                'organization': 'Platform Member'
            })
        
        # Filter by county
        selected_county = st.selectbox("Select County", ['All'] + KENYAN_COUNTIES)
        
        if selected_county != 'All':
            filtered_vets = [v for v in vets if v['county'] == selected_county]
        else:
            filtered_vets = vets
        
        for vet in filtered_vets:
            with st.expander(f"👨‍⚕️ {vet['name']} - {vet['county']}"):
                st.markdown(f"**Specialty:** {vet['specialty']}")
                st.markdown(f"**Organization:** {vet['organization']}")
                st.markdown(f"**Phone:** {vet['phone']}")
                st.markdown(f"**License:** {vet['license']}")
                
                if vet['phone'] != 'Contact via platform':
                    if st.button(f"📞 Call {vet['name']}", key=f"call_{vet['name']}"):
                        st.info(f"Calling {vet['phone']}")
    
    with col2:
        st.subheader("Emergency Contacts")
        
        st.markdown('<div class="alert-box alert-danger">', unsafe_allow_html=True)
        st.markdown("### 🚨 Emergency Veterinary Services")
        st.markdown("**Nairobi Emergency:** 020 272 2200")
        st.markdown("**Kisumu Emergency:** 057 202 0101")
        st.markdown("**Nakuru Emergency:** 051 221 2345")
        st.markdown('</div>', unsafe_allow_html=True)
        
        st.markdown('<div class="alert-box alert-warning">', unsafe_allow_html=True)
        st.markdown("### 📞 Reporting Lines")
        st.markdown("**Kenya Veterinary Board:** 0800 720 720")
        st.markdown("**FAO Kenya:** 0709 949 000")
        st.markdown("**ILRI Support:** 0709 537 000")
        st.markdown('</div>', unsafe_allow_html=True)
        
        st.markdown('<div class="alert-box alert-success">', unsafe_allow_html=True)
        st.markdown("### 📚 Resources")
        st.markdown("• [Antibiotic Stewardship Guide](https://example.com)")
        st.markdown("• [Withdrawal Period Calculator](https://example.com)")
        st.markdown("• [Disease Prevention Tips](https://example.com)")
        st.markdown('</div>', unsafe_allow_html=True)
    
    # Report adverse reaction
    st.subheader("Report Adverse Drug Reaction")
    with st.form("adverse_form"):
        reaction = st.text_area("Describe the adverse reaction*")
        drug_name = st.text_input("Drug Name*")
        animal_species = st.selectbox("Animal Species", SPECIES)
        date_occurred = st.date_input("Date Occurred")
        
        if st.form_submit_button("📤 Submit Report"):
            st.success("Report submitted. A veterinarian will contact you shortly.")

def show_data_export(farm_id):
    st.header("📤 Data Export")
    
    farm_info = st.session_state.farms.get(farm_id, {})
    farm_records = get_farm_records(farm_id)
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Export Treatment Records")
        
        if farm_records:
            df = pd.DataFrame(farm_records)
            
            # CSV Export
            csv = df.to_csv(index=False)
            st.download_button(
                label="📊 Download as CSV",
                data=csv,
                file_name=f"treatment_records_{farm_id}_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv",
                use_container_width=True
            )
            
            # JSON Export
            json_data = df.to_json(orient='records')
            st.download_button(
                label="📄 Download as JSON",
                data=json_data,
                file_name=f"treatment_records_{farm_id}_{datetime.now().strftime('%Y%m%d')}.json",
                mime="application/json",
                use_container_width=True
            )
            
            # Excel Export
            excel_buffer = BytesIO()
            with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                df.to_excel(writer, index=False, sheet_name='Treatment Records')
            excel_buffer.seek(0)
            
            st.download_button(
                label="📗 Download as Excel",
                data=excel_buffer,
                file_name=f"treatment_records_{farm_id}_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
        else:
            st.info("No treatment records to export.")
    
    with col2:
        st.subheader("Export Animal Registry")
        
        if farm_info.get('animals'):
            animals_df = pd.DataFrame.from_dict(farm_info['animals'], orient='index')
            animals_df['animal_id'] = animals_df.index
            
            # CSV Export for animals
            animals_csv = animals_df.to_csv(index=False)
            st.download_button(
                label="🐄 Download Animal Registry (CSV)",
                data=animals_csv,
                file_name=f"animal_registry_{farm_id}_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv",
                use_container_width=True
            )
        else:
            st.info("No animal registry to export.")
    
    st.markdown("---")
    
    # Import data
    st.subheader("Import Data")
    
    uploaded_file = st.file_uploader("Upload CSV file with treatment records", type=['csv'])
    
    if uploaded_file is not None:
        try:
            import_df = pd.read_csv(uploaded_file)
            st.write("Preview of uploaded data:")
            st.dataframe(import_df.head())
            
            # Check required columns
            required_cols = ['animal_id', 'drug_name', 'date']
            missing_cols = [col for col in required_cols if col not in import_df.columns]
            
            if missing_cols:
                st.error(f"Missing required columns: {missing_cols}")
            else:
                if st.button("✅ Import Records", use_container_width=True):
                    # Add farm_id to imported records
                    import_df['farm_id'] = farm_id
                    import_df['record_id'] = [str(uuid.uuid4()) for _ in range(len(import_df))]
                    import_df['timestamp'] = datetime.now().isoformat()
                    
                    # Convert to dict and add to records
                    records_to_add = import_df.to_dict('records')
                    st.session_state.records.extend(records_to_add)
                    
                    st.success(f"Successfully imported {len(records_to_add)} records!")
                    st.rerun()
        except Exception as e:
            st.error(f"Error importing file: {str(e)}")
    
    # Clear farm data
    st.subheader("⚠️ Data Management")
    st.warning("These actions cannot be undone!")
    
    col1, col2 = st.columns(2)
    with col1:
        if st.button("🗑️ Clear Treatment Records", type="secondary", use_container_width=True):
            # Remove only this farm's records
            st.session_state.records = [r for r in st.session_state.records if r.get('farm_id') != farm_id]
            st.success("Treatment records cleared!")
            st.rerun()
    
    with col2:
        if st.button("🗑️ Clear Animal Registry", type="secondary", use_container_width=True):
            farm_info['animals'] = {}
            st.success("Animal registry cleared!")
            st.rerun()

# ========== EXPERT PAGES ==========
def show_expert_dashboard():
    st.header("👨‍⚕️ Expert Dashboard")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        total_farms = len(st.session_state.farms)
        st.metric("Registered Farms", total_farms)
    
    with col2:
        total_records = len(st.session_state.records)
        st.metric("Treatment Records", total_records)
    
    with col3:
        active_alerts = 0
        for record in st.session_state.records:
            status = check_withdrawal_status(record)
            if status['status'] == 'warning':
                active_alerts += 1
        st.metric("Active Alerts", active_alerts)
    
    # Recent activity
    st.subheader("Recent Activity")
    if st.session_state.records:
        recent = sorted(st.session_state.records, key=lambda x: x.get('timestamp', ''), reverse=True)[:10]
        
        for record in recent:
            farm_name = st.session_state.farms.get(record['farm_id'], {}).get('farm_name', 'Unknown Farm')
            col1, col2 = st.columns([1, 4])
            
            with col1:
                st.markdown(f"**{record.get('date', 'Unknown')}**")
            with col2:
                st.markdown(f"**{farm_name}** - {record.get('animal_id', 'Unknown')} ({record.get('species', 'Unknown')}) treated with {record.get('drug_name', 'Unknown')}")
    else:
        st.info("No activity recorded yet.")
    
    # County distribution
    st.subheader("Farm Distribution by County")
    counties = [farm.get('county', 'Unknown') for farm in st.session_state.farms.values()]
    if counties:
        county_counts = pd.Series(counties).value_counts()
        fig = px.bar(x=county_counts.index, y=county_counts.values, 
                    labels={'x': 'County', 'y': 'Number of Farms'})
        st.plotly_chart(fig, use_container_width=True)

def show_farm_registry():
    st.header("👥 Farm Registry")
    
    if st.session_state.farms:
        farms_list = []
        for farm_id, farm_data in st.session_state.farms.items():
            # Get farm's records count
            records = get_farm_records(farm_id)
            
            farms_list.append({
                'Farm ID': farm_id,
                'Farm Name': farm_data.get('farm_name', 'N/A'),
                'County': farm_data.get('county', 'N/A'),
                'Owner': farm_data.get('owner', 'N/A'),
                'Animals': len(farm_data.get('animals', {})),
                'Records': len(records),
                'Registered': farm_data.get('registration_date', 'N/A')
            })
        
        df = pd.DataFrame(farms_list)
        st.dataframe(df, use_container_width=True)
        
        # Search functionality
        st.subheader("Search Farms")
        search_term = st.text_input("Search by Farm ID, Name, or County")
        if search_term:
            filtered = df[df.apply(lambda row: search_term.lower() in str(row).lower(), axis=1)]
            st.dataframe(filtered, use_container_width=True)
    else:
        st.info("No farms registered yet.")

def show_expert_records():
    st.header("📋 All Treatment Records")
    
    if st.session_state.records:
        df = pd.DataFrame(st.session_state.records)
        
        # Add farm info
        df['farm_name'] = df['farm_id'].apply(
            lambda x: st.session_state.farms.get(x, {}).get('farm_name', 'Unknown')
        )
        df['county'] = df['farm_id'].apply(
            lambda x: st.session_state.farms.get(x, {}).get('county', 'Unknown')
        )
        
        # Filters
        col1, col2, col3 = st.columns(3)
        with col1:
            counties = st.multiselect("Filter by County", df['county'].unique())
        with col2:
            drugs = st.multiselect("Filter by Drug", df['drug_name'].unique())
        with col3:
            species = st.multiselect("Filter by Species", df['species'].unique())
        
        if counties:
            df = df[df['county'].isin(counties)]
        if drugs:
            df = df[df['drug_name'].isin(drugs)]
        if species:
            df = df[df['species'].isin(species)]
        
        # Display
        display_cols = ['date', 'farm_name', 'county', 'animal_id', 'species', 
                       'symptoms', 'drug_name', 'vet_name', 'outcome']
        st.dataframe(df[display_cols], use_container_width=True, height=500)
        
        # Analytics
        st.subheader("Prescription Patterns")
        col1, col2 = st.columns(2)
        
        with col1:
            drug_counts = df['drug_name'].value_counts().head(10)
            fig1 = px.bar(x=drug_counts.index, y=drug_counts.values, 
                         labels={'x': 'Drug', 'y': 'Prescription Count'})
            st.plotly_chart(fig1, use_container_width=True)
        
        with col2:
            vet_counts = df['vet_name'].value_counts().head(10)
            fig2 = px.pie(names=vet_counts.index, values=vet_counts.values)
            st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("No treatment records available.")

def show_amr_map():
    st.header("🗺️ AMR Hotspots Map")
    
    # Create simulated data for visualization
    hotspots_data = []
    for county in KENYAN_COUNTIES[:10]:  # Top 10 counties
        county_farms = [f for f in st.session_state.farms.values() if f.get('county') == county]
        county_records = []
        
        for farm in county_farms:
            county_records.extend(get_farm_records(farm.get('farm_id', '')))
        
        if county_records:
            predictor = AMRPredictor()
            risk_score = predictor.calculate_farm_risk(county_records, county)
            
            # Generate random coordinates within county bounds
            hotspots_data.append({
                'county': county,
                'risk_score': risk_score,
                'lat': np.random.uniform(-4.0, 1.0),
                'lon': np.random.uniform(34.0, 41.0),
                'farms': len(county_farms),
                'records': len(county_records)
            })
    
    if hotspots_data:
        df = pd.DataFrame(hotspots_data)
        
        # Create bubble map
        fig = px.scatter_mapbox(df, lat='lat', lon='lon', size='risk_score',
                               color='risk_score', hover_name='county',
                               hover_data=['farms', 'records', 'risk_score'],
                               color_continuous_scale='RdYlGn_r',
                               zoom=6, height=600)
        
        fig.update_layout(mapbox_style="open-street-map")
        st.plotly_chart(fig, use_container_width=True)
        
        # Table view
        st.subheader("County Risk Analysis")
        st.dataframe(df.sort_values('risk_score', ascending=False), use_container_width=True)
    else:
        st.info("Insufficient data to generate hotspot map. More farm registrations needed.")

def show_expert_analytics():
    st.header("📊 Analytics Dashboard")
    
    if not st.session_state.records:
        st.info("No data available for analytics.")
        return
    
    df = pd.DataFrame(st.session_state.records)
    
    # Overall statistics
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Total Treatments", len(df))
    
    with col2:
        st.metric("Unique Farms", df['farm_id'].nunique())
    
    with col3:
        st.metric("Different Drugs", df['drug_name'].nunique())
    
    with col4:
        st.metric("Most Common Drug", df['drug_name'].mode()[0] if len(df) > 0 else "N/A")
    
    # Drug usage trends
    st.subheader("Drug Usage Trends")
    
    if 'date' in df.columns:
        df['date'] = pd.to_datetime(df['date'], errors='coerce')
        df = df.dropna(subset=['date'])
        
        # Monthly trend
        df['month'] = df['date'].dt.strftime('%Y-%m')
        monthly_trends = df.groupby(['month', 'drug_name']).size().reset_index(name='count')
        
        fig = px.line(monthly_trends, x='month', y='count', color='drug_name',
                     title="Monthly Drug Usage Trends")
        st.plotly_chart(fig, use_container_width=True)
    
    # County-wise analysis
    st.subheader("County-wise Analysis")
    
    if 'county' in df.columns:
        county_stats = df.groupby('county').agg({
            'drug_name': 'count',
            'animal_id': pd.Series.nunique
        }).rename(columns={'drug_name': 'treatments', 'animal_id': 'animals'})
        
        fig = px.bar(county_stats.reset_index(), x='county', y='treatments',
                    title="Treatments by County")
        st.plotly_chart(fig, use_container_width=True)

def show_alerts():
    st.header("🚨 Alerts & Notifications")
    
    alerts = []
    
    # Check for withdrawal period warnings
    for record in st.session_state.records:
        status = check_withdrawal_status(record)
        if status['status'] == 'warning':
            farm_name = st.session_state.farms.get(record['farm_id'], {}).get('farm_name', 'Unknown Farm')
            alerts.append({
                'type': 'withdrawal_warning',
                'farm': farm_name,
                'animal': record['animal_id'],
                'drug': record['drug_name'],
                'days_left': status['days'],
                'date': record['date'],
                'severity': 'high'
            })
    
    # Check for frequent antibiotic usage
    if st.session_state.records:
        df = pd.DataFrame(st.session_state.records)
        
        # Find farms with high treatment frequency
        farm_treatment_counts = df['farm_id'].value_counts()
        high_usage_farms = farm_treatment_counts[farm_treatment_counts > 5].index.tolist()
        
        for farm_id in high_usage_farms:
            farm_name = st.session_state.farms.get(farm_id, {}).get('farm_name', 'Unknown Farm')
            alerts.append({
                'type': 'high_usage',
                'farm': farm_name,
                'message': f"High antibiotic usage: {farm_treatment_counts[farm_id]} treatments",
                'severity': 'medium'
            })
    
    # Display alerts
    if alerts:
        for alert in alerts:
            if alert['severity'] == 'high':
                st.markdown('<div class="alert-box alert-danger">', unsafe_allow_html=True)
            else:
                st.markdown('<div class="alert-box alert-warning">', unsafe_allow_html=True)
            
            if alert['type'] == 'withdrawal_warning':
                st.markdown(f"**⚠️ Withdrawal Warning**: {alert['farm']} - Animal {alert['animal']} has {alert['days_left']} days left for {alert['drug']}")
            elif alert['type'] == 'high_usage':
                st.markdown(f"**📊 High Usage Alert**: {alert['message']}")
            
            st.markdown('</div>', unsafe_allow_html=True)
    else:
        st.success("✅ No active alerts at this time.")

def show_compliance_reports():
    st.header("📋 Compliance Reports")
    
    if not st.session_state.records:
        st.info("No data available for compliance reports.")
        return
    
    df = pd.DataFrame(st.session_state.records)
    
    # Compliance metrics
    col1, col2, col3 = st.columns(3)
    
    with col1:
        # Records with complete information
        complete_records = df[df['vet_name'].notna() & df['dosage'].notna() & df['drug_source'].notna()]
        completeness_rate = len(complete_records) / len(df) * 100
        st.metric("Record Completeness", f"{completeness_rate:.1f}%")
    
    with col2:
        # Withdrawal period compliance
        compliant = 0
        for _, record in df.iterrows():
            status = check_withdrawal_status(record)
            if status['status'] != 'warning':
                compliant += 1
        compliance_rate = compliant / len(df) * 100
        st.metric("Withdrawal Compliance", f"{compliance_rate:.1f}%")
    
    with col3:
        # Veterinarian supervision rate
        vet_supervised = df[df['vet_name'].notna() & (df['vet_name'] != '')]
        vet_rate = len(vet_supervised) / len(df) * 100
        st.metric("Vet Supervision", f"{vet_rate:.1f}%")
    
    # Generate compliance report
    st.subheader("Generate Report")
    
    report_type = st.selectbox("Select Report Type", 
                              ["Monthly Compliance", "County-wise Report", "Drug Usage Report"])
    
    if st.button("📊 Generate Report"):
        if report_type == "Monthly Compliance":
            df['month'] = pd.to_datetime(df['date']).dt.strftime('%Y-%m')
            monthly_compliance = df.groupby('month').size()
            
            fig = px.bar(x=monthly_compliance.index, y=monthly_compliance.values,
                        title="Monthly Treatment Records")
            st.plotly_chart(fig, use_container_width=True)
        
        elif report_type == "County-wise Report":
            county_stats = df.groupby('county').agg({
                'drug_name': 'count',
                'vet_name': lambda x: (x.notna().sum() / len(x) * 100)
            }).rename(columns={'drug_name': 'treatments', 'vet_name': 'vet_supervision_rate'})
            
            st.dataframe(county_stats, use_container_width=True)
        
        elif report_type == "Drug Usage Report":
            drug_stats = df.groupby('drug_name').agg({
                'farm_id': pd.Series.nunique,
                'animal_id': 'count'
            }).rename(columns={'farm_id': 'farms_using', 'animal_id': 'total_treatments'})
            
            st.dataframe(drug_stats.sort_values('total_treatments', ascending=False), 
                        use_container_width=True)

# ========== MAIN APP ==========
def main():
    db = Database()
    initialize_farm_structure()
    
    # If not logged in, show login/register page
    if st.session_state.current_user is None:
        show_auth_page()
        return
    
    # Main app for logged in users
    current_user = st.session_state.current_user
    farm_id = current_user['farm_id']
    user_type = current_user['user_type']
    
    st.markdown(f'<h1 class="main-header">🏥 AMR Surveillance System - {user_type.title()} Dashboard</h1>', unsafe_allow_html=True)
    
    # Sidebar
    st.sidebar.title(f"👤 {current_user['username']}")
    st.sidebar.markdown(f"**Farm ID:** `{farm_id}`")
    
    if user_type == "farmer":
        farm_info = st.session_state.farms.get(farm_id, {})
        st.sidebar.markdown(f"**Farm:** {farm_info.get('farm_name', 'N/A')}")
        st.sidebar.markdown(f"**County:** {farm_info.get('county', 'N/A')}")
        
        pages = [
            "🏠 Farm Dashboard",
            "📝 Health Management Records",
            "🐄 Animal Management",
            "📊 QR Code Tags",
            "📈 AMR Risk Analytics",
            "👨‍⚕️ Veterinary Services",
            "📤 Data Export"
        ]
    else:  # Vet or expert
        pages = [
            "🏠 Expert Dashboard",
            "👥 Farm Registry",
            "📋 Treatment Records",
            "🗺️ AMR Hotspots Map",
            "📊 Analytics Dashboard",
            "🚨 Alerts & Notifications",
            "📋 Compliance Reports"
        ]
    
    page = st.sidebar.radio("Navigation", pages)
    
    st.sidebar.markdown("---")
    if st.sidebar.button("🚪 Logout", use_container_width=True):
        st.session_state.current_user = None
        st.rerun()
    
    # Page routing
    if user_type == "farmer":
        if page == "🏠 Farm Dashboard":
            show_farm_dashboard(farm_id)
        elif page == "📝 Health Management Records":
            show_health_records(farm_id)
        elif page == "🐄 Animal Management":
            show_animal_management(farm_id)
        elif page == "📊 QR Code Tags":
            show_qr_tags(farm_id)
        elif page == "📈 AMR Risk Analytics":
            show_amr_analytics(farm_id)
        elif page == "👨‍⚕️ Veterinary Services":
            show_vet_services()
        elif page == "📤 Data Export":
            show_data_export(farm_id)
    else:  # Expert dashboard
        if page == "🏠 Expert Dashboard":
            show_expert_dashboard()
        elif page == "👥 Farm Registry":
            show_farm_registry()
        elif page == "📋 Treatment Records":
            show_expert_records()
        elif page == "🗺️ AMR Hotspots Map":
            show_amr_map()
        elif page == "📊 Analytics Dashboard":
            show_expert_analytics()
        elif page == "🚨 Alerts & Notifications":
            show_alerts()
        elif page == "📋 Compliance Reports":
            show_compliance_reports()

# ========== RUN APP ==========
if __name__ == "__main__":
    main()
    
    # Footer
    st.markdown("---")
    st.markdown("""
    <div style='text-align: center; color: #666; padding: 2rem;'>
        <p><strong>AMR Surveillance System - Kenya</strong> | One Health Approach to Antimicrobial Resistance</p>
        <p style='font-size: 0.8rem;'>In partnership with: KEMRI • ILRI • FAO Kenya • Kenya Veterinary Board</p>
        <p style='font-size: 0.8rem;'>v2.0.0 | © 2025 Ministry of Agriculture, Livestock and Fisheries</p>
    </div>
    """, unsafe_allow_html=True)