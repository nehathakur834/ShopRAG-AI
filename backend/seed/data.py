"""Deterministic demo data definitions (no randomness at import time)."""

from __future__ import annotations

FIRST_NAMES = [
    "Aarav", "Ananya", "Vivaan", "Diya", "Aditya", "Ishita", "Kabir", "Meera",
    "Rohan", "Saanvi", "Arjun", "Anika", "Karan", "Riya", "Dev", "Neha",
    "Siddharth", "Pooja", "Rahul", "Tara",
]
LAST_NAMES = [
    "Sharma", "Verma", "Iyer", "Nair", "Patel", "Reddy", "Gupta", "Menon",
    "Kapoor", "Chopra",
]

CITIES = [
    ("Bengaluru", "Karnataka", "560001"),
    ("Mumbai", "Maharashtra", "400001"),
    ("New Delhi", "Delhi", "110001"),
    ("Chennai", "Tamil Nadu", "600001"),
    ("Hyderabad", "Telangana", "500001"),
    ("Pune", "Maharashtra", "411001"),
    ("Kolkata", "West Bengal", "700001"),
    ("Ahmedabad", "Gujarat", "380001"),
    ("Jaipur", "Rajasthan", "302001"),
    ("Kochi", "Kerala", "682001"),
]

STREETS = [
    "MG Road", "Indiranagar 2nd Stage", "Banjara Hills", "Salt Lake Sector 5",
    "Koramangala 5th Block", "Anna Nagar", "Viman Nagar", "Satellite Road",
    "Park Street", "Jubilee Hills",
]

CATALOG: dict[str, dict] = {
    "Shoes": {
        "emoji": "👟",
        "nouns": ["Running Shoes", "Canvas Sneakers", "Trail Runners", "Walking Shoes", "Court Sneakers"],
        "adjectives": ["Aero", "Stride", "Terra", "Pulse", "Drift", "Velocity", "Urban", "Summit", "Flex", "Momentum", "Breeze", "Orbit"],
        "sizes": ["6", "7", "8", "9", "10"],
        "colors": ["black", "white", "blue", "grey"],
        "material": "breathable mesh",
        "price_range": (149900, 499900),
    },
    "Apparel": {
        "emoji": "👕",
        "nouns": ["Cotton Shirt", "Linen Shirt", "Oversized T-Shirt", "Chino Trousers", "Kurta", "Hoodie", "Polo T-Shirt"],
        "adjectives": ["Everyday", "Coastal", "Studio", "Monsoon", "Essential", "Metro", "Weekend", "Heritage", "Classic", "Breeze", "Urban", "Loom"],
        "sizes": ["S", "M", "L", "XL"],
        "colors": ["white", "black", "navy", "olive", "beige"],
        "material": "soft cotton",
        "price_range": (69900, 299900),
    },
    "Electronics": {
        "emoji": "🎧",
        "nouns": ["Wireless Earbuds", "Bluetooth Speaker", "Smart Watch", "Power Bank", "Mechanical Keyboard", "USB-C Hub"],
        "adjectives": ["Nova", "Echo", "Pulse", "Flux", "Pebble", "Vertex", "Aura", "Signal", "Compact", "Quantum", "Swift", "Clear"],
        "sizes": ["Standard"],
        "colors": ["black", "white", "silver"],
        "material": "recycled aluminium",
        "price_range": (99900, 1299900),
    },
    "Home & Kitchen": {
        "emoji": "🏠",
        "nouns": ["Ceramic Mug Set", "Cotton Bedsheet", "Storage Basket", "Table Lamp", "Non-stick Pan", "Glass Container Set"],
        "adjectives": ["Nordic", "Terracotta", "Linen", "Copper", "Minimal", "Warm", "Stackable", "Everyday", "Artisan", "Soft", "Modern", "Rustic"],
        "sizes": ["Standard"],
        "colors": ["white", "beige", "grey", "teal"],
        "material": "durable stoneware",
        "price_range": (49900, 599900),
    },
    "Beauty": {
        "emoji": "🧴",
        "nouns": ["Vitamin C Serum", "Hydrating Moisturiser", "Lip Balm Trio", "Clay Face Mask", "Sunscreen SPF 50", "Body Lotion"],
        "adjectives": ["Glow", "Pure", "Daily", "Botanical", "Dew", "Calm", "Bright", "Gentle", "Herbal", "Fresh", "Velvet", "Clear"],
        "sizes": ["30 ml", "50 ml", "100 ml"],
        "colors": ["white", "pink", "green"],
        "material": "dermatologist-tested formulation",
        "price_range": (29900, 249900),
    },
    "Accessories": {
        "emoji": "🎒",
        "nouns": ["Canvas Backpack", "Leather Wallet", "Analog Watch", "Sunglasses", "Laptop Sleeve", "Travel Belt Bag"],
        "adjectives": ["Trail", "Compact", "Heritage", "Everyday", "Urban", "Voyage", "Metro", "Field", "Classic", "Nomad", "Slim", "Weekender"],
        "sizes": ["Standard"],
        "colors": ["black", "brown", "navy", "olive"],
        "material": "water-resistant canvas",
        "price_range": (39900, 499900),
    },
}

# Product types added after the initial 300-product seed so the catalogue is no
# longer limited to the original photo pool (frontend/img/products).
NEW_PRODUCT_TYPES: dict[str, list[str]] = {
    "Shoes": [
        "Hiking Boots", "Slip-On Loafers", "Football Cleats", "Sports Sandals", "Chelsea Boots", "Ballet Flats",
        "Kolhapuri Sandals", "Boat Shoes", "High-Top Sneakers", "Leather Derbies", "Slide Sandals", "Ankle Boots",
        "Oxford Shoes", "Rain Boots", "Espadrilles", "Gym Trainers", "Monk Strap Shoes", "Trekking Sandals",
        "Brogue Shoes", "Slingback Heels", "Block Heel Sandals", "Peshawari Sandals", "Snow Boots", "Water Shoes",
    ],
    "Apparel": [
        "Denim Jacket", "Puffer Jacket", "Cargo Shorts", "Track Pants", "Sweatshirt", "Maxi Dress",
        "Formal Blazer", "Knit Cardigan", "Palazzo Pants", "Graphic T-Shirt", "Cargo Joggers", "Wrap Dress",
        "Flannel Shirt", "Ribbed Tank Top", "Pleated Skirt", "Linen Shorts", "Quilted Jacket",
        "Anarkali Kurta", "Slim Fit Jeans",
        "Corduroy Trousers", "Turtleneck Sweater", "Chikankari Kurta", "A-Line Dress", "Denim Skirt",
        "Rain Jacket", "Sleeveless Blouse",
    ],
    "Electronics": [
        "Over-Ear Headphones", "Wireless Mouse", "Portable Projector", "FHD Webcam", "Smart Speaker", "Tablet Stand",
        "Gaming Controller", "Smart Bulb", "Fitness Band", "Wireless Charger", "Laptop Cooling Pad", "Digital Voice Recorder",
        "Action Camera", "Bluetooth Soundbar", "Smart Plug", "Laptop Stand", "Wireless Keyboard", "Portable SSD",
        "Smart Doorbell", "LED Desk Lamp", "Mini Tripod", "Car Phone Mount", "USB Microphone", "Smart Scale",
    ],
    "Home & Kitchen": [
        "Cast Iron Skillet", "Ceramic Dinner Plates", "Cotton Throw Blanket", "Wall Clock", "Stainless Steel Kettle",
        "Bamboo Cutting Board", "Ceramic Vase", "Bamboo Laundry Basket", "Electric Induction Cooktop",
        "Cushion Cover Set", "Stainless Steel Tiffin Set", "Wall Shelf",
        "French Press Coffee Maker", "Wooden Serving Tray", "Pressure Cooker", "Bath Towel Set",
        "Aroma Diffuser", "Glass Storage Jars",
        "Ceramic Planter", "Cotton Apron", "Steel Water Bottle", "Silicone Spatula Set", "Bath Mat",
        "Bamboo Dish Rack",
    ],
    "Beauty": [
        "Aloe Vera Gel", "Charcoal Face Wash", "Argan Hair Oil", "Sheet Mask Pack", "Rose Water Toner", "Under Eye Cream",
        "Kajal Pencil", "Matte Lipstick", "Biotin Shampoo", "Coffee Body Scrub", "Hair Serum", "Nail Care Kit",
        "Micellar Water", "Body Butter", "Eyeliner Pen", "Blush Compact", "Beard Oil",
        "Face Cleansing Brush", "Lip Gloss", "Hair Mask", "Body Wash", "Highlighter Palette",
    ],
    "Accessories": [
        "Leather Belt", "Wool Beanie", "Silk Scarf", "Crossbody Bag", "Card Holder",
        "Baseball Cap", "Leather Gloves", "Pendant Necklace", "Umbrella", "Passport Holder",
        "Travel Duffel Bag", "Chronograph Watch", "Stud Earrings", "Cotton Tote Bag", "Leather Journal",
        "Silver Bracelet", "Luggage Tag", "Reading Glasses", "Phone Crossbody Pouch", "Wool Muffler",
    ],
}

for _category, _new_nouns in NEW_PRODUCT_TYPES.items():
    CATALOG[_category]["nouns"].extend(_new_nouns)

CATEGORY_QUOTAS = {
    "Shoes": 50,
    "Apparel": 70,
    "Electronics": 50,
    "Home & Kitchen": 50,
    "Beauty": 40,
    "Accessories": 40,
}

PAYMENT_METHODS = ["UPI", "CARD", "NETBANKING", "COD"]
CARRIERS = ["Delhivery", "BlueDart", "Ekart", "India Post"]
DELAY_REASONS = [
    "Weather disruption at the sorting hub",
    "High festival volume delayed line-haul movement",
    "Address could not be located on the first attempt",
    "Local transport strike in the destination city",
]

RETURN_REASONS = [
    "Wrong size delivered",
    "Item arrived damaged",
    "Changed my mind",
    "Colour does not match the description",
    "Received the wrong item",
]

TICKET_SUBJECTS = {
    "LOST_DELIVERY": "Shipment has not moved for several days",
    "PAYMENT_DISPUTE": "Possible duplicate card charge",
    "REFUND_INVESTIGATION": "Refund not visible in bank account",
    "MISSING_ORDER": "Order confirmation email missing",
    "ORDER_ISSUE": "Need help with a delivered item",
    "HUMAN_SUPPORT": "Please connect me to a human",
}

DEMO_PASSWORD = "Demo@12345"
ADMIN_PASSWORD = "Admin@12345"
