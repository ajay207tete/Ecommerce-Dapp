from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field, EmailStr, ConfigDict
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
from pathlib import Path
import os
import logging
import uuid
import jwt
import bcrypt
import json
import resend
import base64
import hashlib
import hmac
import httpx
from payment_handler import CashfreePayment, NOWPaymentsHandler
from nft_security import verify_ton_proof

# =========================
# LOAD ENV
# =========================

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

mongo_url = os.getenv("MONGO_URL")
db_name = os.getenv("DB_NAME")

if not mongo_url:
    raise Exception("MONGO_URL missing")

if not db_name:
    raise Exception("DB_NAME missing")

client = AsyncIOMotorClient(mongo_url)
db = client[db_name]

# =========================
# APP
# =========================

app = FastAPI()
api_router = APIRouter(prefix="/api")

security = HTTPBearer()

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "10080")
)

resend.api_key= os.getenv("RESEND_API_KEY")

# =========================
# LOGGER
# =========================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)

# =========================
# MODELS
# =========================

class User(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    email: EmailStr
    wallet_address: Optional[str] = None
    wallet_verified: bool = False
    genesis_sbt_minted: bool = False
    genesis_sbt_address: Optional[str] = None
    role: str = "user"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class UserRegister(BaseModel):
    email: EmailStr
    password: str
    wallet_address: Optional[str] = None


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class WalletUpdate(BaseModel):
    wallet_address: str


class Product(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str
    price: float
    images: List[str] = []
    stock: int = 0
    category: str = ""
    sizes: List[str] = ["S", "M", "L", "XL"]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Service(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str
    price: float
    duration: str = ""
    category: str = ""
    images: List[str] = []
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CartItem(BaseModel):
    item_id: str
    item_type: str
    name: str
    price: float
    quantity: int = 1


class ShippingAddress(BaseModel):
    full_name: str
    address: str
    city: str
    postal_code: str
    country: str
    phone: Optional[str] = None


class Order(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    items: List[CartItem]
    total: float
    status: str = "pending"
    payment_id: Optional[str] = None
    shipping_address: Optional[ShippingAddress] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Payment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    order_id: str
    amount: float
    currency: str = "usd"
    method: str
    status: str = "pending"
    tx_hash: Optional[str] = None
    pay_address: Optional[str] = None
    pay_amount: Optional[float] = None
    payment_provider_id: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Reward(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    reward_type: str
    amount: float = 0
    description: str = ""
    status: str = "pending"
    earned_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class NFT(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    nft_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    nft_type: str
    nft_index: Optional[int] = None
    owner_wallet: str
    collection_address: Optional[str] = None
    nft_item_address: Optional[str] = None
    metadata_uri: Optional[str] = None
    metadata: Dict[str, Any] = {}
    mint_status: str = "PENDING"
    order_id: Optional[str] = None
    booking_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    tx_hash: Optional[str] = None
    minted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class WalletVerify(BaseModel):
    wallet_address: str
    proof: Dict[str, Any]


class MintProductRequest(BaseModel):
    order_id: str
    idempotency_key: Optional[str] = None


class MintHotelRequest(BaseModel):
    booking_id: str
    idempotency_key: Optional[str] = None


class SocialTask(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    task_type: str
    task_url: str
    reward_amount: float
    status: str = "pending"
    completed_at: Optional[datetime] = None


class HotelBookingRequest(BaseModel):
    hotel_id: str
    hotel_name: str
    check_in: str
    check_out: str
    guests: int
    nights: int
    room_type: str
    total: float
    full_name: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    hotel_image: Optional[str] = None


# =========================
# UTILS
# =========================

def hash_password(password: str) -> str:
    return bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(
        password.encode("utf-8"),
        hashed.encode("utf-8")
    )


def create_access_token(data: dict) -> str:
    to_encode = data.copy()

    expire = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    to_encode.update({"exp": expire})

    return jwt.encode(
        to_encode,
        JWT_SECRET,
        algorithm=JWT_ALGORITHM
    )


async def pin_json_metadata(metadata: Dict[str, Any]) -> str:
    pinata_jwt = os.getenv("PINATA_JWT")
    if not pinata_jwt:
        raise HTTPException(status_code=503, detail="IPFS is not configured")
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            "https://api.pinata.cloud/pinning/pinJSONToIPFS",
            headers={"Authorization": f"Bearer {pinata_jwt}", "Content-Type": "application/json"},
            json={"pinataContent": metadata, "pinataMetadata": {"name": f"thruster-{uuid.uuid4()}"}}
        )
        response.raise_for_status()
        cid = response.json()["IpfsHash"]
        return f"ipfs://{cid}"


async def submit_mint_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    minter_url = os.getenv("NFT_MINTER_URL")
    minter_token = os.getenv("NFT_MINTER_TOKEN")
    if not minter_url or not minter_token:
        raise HTTPException(status_code=503, detail="NFT minting service is not configured")
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{minter_url.rstrip('/')}/mint",
            headers={"Authorization": f"Bearer {minter_token}", "Content-Type": "application/json"},
            json=payload
        )
        response.raise_for_status()
        return response.json()


# =========================
# EMAIL
# =========================

async def send_welcome_email(user_email: str):
    try:
        resend.Emails.send({
            "from": "Thruster <info@thruster.in>",
            "to": [user_email],
            "subject": "Welcome to Thruster 🚀",
            "html": """
            <div style="font-family:Arial;padding:30px;background:#f8f9fb;">
                <div style="max-width:650px;margin:auto;background:white;padding:40px;border-radius:14px;">
                    <h1>Welcome to Thruster </h1>

                    <p>Your account has been successfully created.</p>

                    <p>
                        Thruster is India's blockchain-powered commerce platform.
                    </p>

                    <a href="https://thruster.in"
                       style="
                        display:inline-block;
                        margin-top:20px;
                        background:#111;
                        color:white;
                        padding:14px 28px;
                        border-radius:10px;
                        text-decoration:none;
                        font-weight:bold;
                       ">
                        Explore Platform
                    </a>
                </div>
            </div>
            """
        })

        logger.info(f"Welcome email sent to {user_email}")

    except Exception as e:
        logger.error(f"Resend Error: {e}")


# =========================
# AUTH
# =========================

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> User:

    try:
        token = credentials.credentials

        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM]
        )

        user_id = payload.get("sub")

        if not user_id:
            raise HTTPException(
                status_code=401,
                detail="Invalid token"
            )

        user_data = await db.users.find_one(
            {"id": user_id},
            {"_id": 0}
        )

        if not user_data:
            raise HTTPException(
                status_code=401,
                detail="User not found"
            )

        return User(**user_data)

    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail="Token expired"
        )

    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Invalid token"
        )


# =========================
# AUTH ROUTES
# =========================

@api_router.post("/auth/register")
async def register(user_data: UserRegister):

    existing = await db.users.find_one({
        "email": user_data.email
    })

    if existing:
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )

    user = User(
        email=user_data.email,
        wallet_address=user_data.wallet_address
    )

    user_doc = user.model_dump()

    user_doc["password_hash"] = hash_password(
        user_data.password
    )

    await db.users.insert_one(user_doc)

    await send_welcome_email(user.email)

    token = create_access_token({
        "sub": user.id,
        "email": user.email
    })

    return {
        "token": token,
        "user": user
    }


@api_router.post("/auth/login")
async def login(credentials: UserLogin):

    user_data = await db.users.find_one(
        {"email": credentials.email},
        {"_id": 0}
    )

    if not user_data:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    if not verify_password(
        credentials.password,
        user_data["password_hash"]
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    token = create_access_token({
        "sub": user_data["id"],
        "email": user_data["email"]
    })

    return {
        "token": token,
        "user": User(**user_data)
    }


@api_router.get("/auth/me")
async def get_me(
    current_user: User = Depends(get_current_user)
):
    return current_user


@api_router.patch("/auth/update-wallet")
async def update_wallet(
    wallet_data: WalletUpdate,
    current_user: User = Depends(get_current_user)
):

    await db.users.update_one(
        {"id": current_user.id},
        {
            "$set": {
                "wallet_address": wallet_data.wallet_address
            }
        }
    )

    return {
        "message": "Wallet updated successfully"
    }


# =========================
# PRODUCTS
# =========================

@api_router.get("/products")
async def get_products(category: Optional[str] = None):

    query = {}

    if category:
        query["category"] = category

    products = await db.products.find(
        query,
        {"_id": 0}
    ).to_list(100)

    return products

@api_router.get("/products/{product_id}")
async def get_product(product_id: str):

    product = await db.products.find_one(
        {"id": product_id},
        {"_id": 0}
    )

    if not product:
        raise HTTPException(
            status_code=404,
            detail="Product not found"
        )

    return product

@api_router.post("/products")
async def create_product(
    product: Product,
    current_user: User = Depends(get_current_user)
):

    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )

    await db.products.insert_one(
        product.model_dump()
    )

    return product


# =========================
# SERVICES
# =========================

@api_router.get("/services")
async def get_services(category: Optional[str] = None):

    query = {}

    if category:
        query["category"] = category

    services = await db.services.find(
        query,
        {"_id": 0}
    ).to_list(100)

    return services

@api_router.get("/services/{service_id}")
async def get_service(service_id: str):

    service = await db.services.find_one(
        {"id": service_id},
        {"_id": 0}
    )

    if not service:
        raise HTTPException(
            status_code=404,
            detail="Service not found"
        )

    return service

@api_router.post("/services")
async def create_service(
    service: Service,
    current_user: User = Depends(get_current_user)
):

    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )

    await db.services.insert_one(
        service.model_dump()
    )

    return service


# =========================
# CART
# =========================

@api_router.post("/cart")
async def add_to_cart(
    item: CartItem,
    current_user: User = Depends(get_current_user)
):

    cart = await db.carts.find_one(
        {"user_id": current_user.id},
        {"_id": 0}
    )

    if not cart:
        cart = {
            "user_id": current_user.id,
            "items": []
        }

    existing_item = next(
        (
            i for i in cart["items"]
            if i["item_id"] == item.item_id
        ),
        None
    )

    if existing_item:
        existing_item["quantity"] += item.quantity
    else:
        cart["items"].append(item.model_dump())

    await db.carts.update_one(
        {"user_id": current_user.id},
        {
            "$set": {
                "items": cart["items"]
            }
        },
        upsert=True
    )

    return cart


@api_router.get("/cart")
async def get_cart(
    current_user: User = Depends(get_current_user)
):

    cart = await db.carts.find_one(
        {"user_id": current_user.id},
        {"_id": 0}
    )

    if not cart:
        return {
            "user_id": current_user.id,
            "items": []
        }

    return cart


# =========================
# ORDERS
# =========================

@api_router.post("/orders")
async def create_order(
    shipping_address: ShippingAddress,
    current_user: User = Depends(get_current_user)
):

    cart = await db.carts.find_one(
        {"user_id": current_user.id},
        {"_id": 0}
    )

    if not cart or not cart.get("items"):
        raise HTTPException(
            status_code=400,
            detail="Cart is empty"
        )

    total = sum(
        item["price"] * item["quantity"]
        for item in cart["items"]
    )

    order = Order(
        user_id=current_user.id,
        items=[
            CartItem(**item)
            for item in cart["items"]
        ],
        total=total,
        shipping_address=shipping_address
    )

    await db.orders.insert_one(
        order.model_dump()
    )

    return order

@api_router.get("/orders")
async def get_orders(
    current_user: User = Depends(get_current_user)
):

    orders = await db.orders.find(
        {"user_id": current_user.id},
        {"_id": 0}
    ).to_list(100)

    return orders

# =========================
# HOTEL BOOKING
# =========================

@api_router.post("/orders/hotel-booking")
async def create_hotel_booking(
    booking: HotelBookingRequest,
    current_user: User = Depends(get_current_user)
):

    order = Order(
        user_id=current_user.id,
        items=[
            CartItem(
                item_id=booking.hotel_id,
                item_type="hotel_booking",
                name=booking.hotel_name,
                price=booking.total,
                quantity=1
            )
        ],
        total=booking.total
    )

    order_doc = order.model_dump()

    order_doc["booking_details"] = {
    "hotel_name": booking.hotel_name,
    "guest_name": booking.full_name,
    "guest_phone": booking.phone,
    "location": booking.location,
    "check_in": booking.check_in,
    "check_out": booking.check_out,
    "guests": booking.guests,
    "nights": booking.nights,
    "room_type": booking.room_type,
    "hotel_image": booking.hotel_image
}

    await db.orders.insert_one(order_doc)

    return order


# =========================
# PAYMENT STATUS
# =========================

@api_router.get("/payments/{payment_id}/status")
async def get_payment_status(
    payment_id: str,
    current_user: User = Depends(get_current_user)
):

    payment = await db.payments.find_one(
        {"id": payment_id},
        {"_id": 0}
    )

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    return payment

# =========================
# CASHFREE PAYMENT
# =========================

import requests

CASHFREE_APP_ID = os.getenv("CASHFREE_CLIENT_ID")
CASHFREE_SECRET_KEY = os.getenv("CASHFREE_CLIENT_SECRET")

CASHFREE_BASE_URL = "https://api.cashfree.com/pg"


@api_router.post("/payments/create-inr")
async def create_inr_payment(
    order_id: str,
    current_user: User = Depends(get_current_user)
):

    order = await db.orders.find_one(
        {"id": order_id},
        {"_id": 0}
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    cashfree_order_id = f"thruster_{uuid.uuid4().hex[:12]}"

    headers = {
        "x-client-id": CASHFREE_APP_ID,
        "x-client-secret": CASHFREE_SECRET_KEY,
        "x-api-version": "2023-08-01",
        "Content-Type": "application/json"
    }

    payload = {
        "order_id": cashfree_order_id,
        "order_amount": float(order["total"]),
        "order_currency": "INR",
        "customer_details": {
            "customer_id": current_user.id,
            "customer_email": current_user.email,
            "customer_phone": (
                order.get("shipping_address", {})
                .get("phone", "9999999999")
            )
        },
        "order_meta": {
            "return_url":
            f"https://www.thruster.in/payment-success?order_id={order_id}"
        }
    }

    try:

        response = requests.post(
            f"{CASHFREE_BASE_URL}/orders",
            headers=headers,
            json=payload
        )

        data = response.json()

        logger.info(f"CASHFREE STATUS CODE: {response.status_code}")
        logger.info(f"CASHFREE RESPONSE: {data}")

        if response.status_code not in [200, 201]:

            logger.error("CASHFREE FAILED")

            raise HTTPException(
                status_code=400,
                detail=data
            )

        payment = Payment(
            order_id=order_id,
            amount=order["total"],
            currency="INR",
            method="cashfree",
            status="pending",
            payment_provider_id=data["cf_order_id"]
        )

        await db.payments.insert_one(
            payment.model_dump()
        )

        await db.orders.update_one(
            {"id": order_id},
            {
                "$set": {
                    "payment_id": payment.id
                }
            }
        )

        return {
            "success": True,
            "payment_session_id": data["payment_session_id"],
            "cf_order_id": data["cf_order_id"]
        }

    except HTTPException as e:
        raise e

    except Exception as e:

        logger.error(str(e))

        raise HTTPException(
            status_code=500,
            detail=f"Cashfree Error: {str(e)}"
        )
  
# =========================
# NOWPAYMENTS CRYPTO PAYMENT
# =========================

NOWPAYMENTS_API_KEY = os.getenv("NOWPAYMENTS_API_KEY")

@api_router.post("/payments/create-crypto")
async def create_crypto_payment(
    order_id: str,
    pay_currency: str = "ton",
    current_user: User = Depends(get_current_user)
):

    order = await db.orders.find_one(
        {"id": order_id},
        {"_id": 0}
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    headers = {
        "x-api-key": NOWPAYMENTS_API_KEY,
        "Content-Type": "application/json"
    }

    payload = {
        "price_amount": float(order["total"]),
        "price_currency": "usd",
        "pay_currency": pay_currency,
        "order_id": order_id,
        "order_description": "Thruster Order Payment",
        "ipn_callback_url":
        "https://www.thruster.in/api/payments/ipn",

        "success_url":
        f"https://www.thruster.in/payment-success?order_id={order_id}",

        "cancel_url":
        "https://www.thruster.in/checkout"
    }

    try:

        response = requests.post(
            "https://api.nowpayments.io/v1/payment",
            headers=headers,
            json=payload
        )

        data = response.json()

        print(data)

        if response.status_code not in [200, 201]:
            raise HTTPException(
                status_code=400,
                detail=data
            )

        payment = Payment(
            order_id=order_id,
            amount=order["total"],
            currency=pay_currency,
            method="nowpayments",
            status="pending",
            payment_provider_id=str(data["payment_id"]),
            pay_address=data.get("pay_address"),
            pay_amount=data.get("pay_amount")
        )

        await db.payments.insert_one(
            payment.model_dump()
        )

        await db.orders.update_one(
            {"id": order_id},
            {
                "$set": {
                    "payment_id": payment.id
                }
            }
        )

        return {
            "success": True,
            "payment_url": data.get("invoice_url"),
            "payment_id": data["payment_id"],
            "pay_address": data.get("pay_address"),
            "pay_amount": data.get("pay_amount"),
            "currency": pay_currency,
            "amount": order["total"]
        }

    except Exception as e:

        print(str(e))

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

# =========================
# PAYMENT SUCCESS
# =========================

@api_router.post("/payments/verify")
async def verify_payment(
    order_id: str,
    current_user: User = Depends(get_current_user)
):

    order = await db.orders.find_one(
        {"id": order_id},
        {"_id": 0}
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    payment = await db.payments.find_one(
        {"order_id": order_id},
        {"_id": 0}
    )

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    if order.get("user_id") != current_user.id:
        raise HTTPException(status_code=403, detail="Payment does not belong to this user")

    provider_status = None
    try:
        if payment.get("method") == "cashfree":
            provider_status = (await CashfreePayment().get_order_status(order_id)).get("order_status")
        elif payment.get("method") == "nowpayments":
            provider_status = (await NOWPaymentsHandler().get_payment_status(
                payment.get("payment_provider_id")
            )).get("payment_status")
    except Exception as exc:
        logger.error("Payment provider verification failed: %s", exc)
        raise HTTPException(status_code=502, detail="Payment provider could not verify status")

    confirmed = provider_status in ("PAID", "SUCCESS", "finished", "confirmed")
    if not confirmed:
        await db.payments.update_one({"id": payment["id"]}, {"$set": {"status": provider_status or "pending"}})
        raise HTTPException(status_code=409, detail="Payment is not confirmed")

    # Mark success only after provider confirmation
    await db.payments.update_one(
        {"id": payment["id"]},
        {
            "$set": {
                "status": "completed"
            }
        }
    )

    # MARK ORDER SUCCESS
    await db.orders.update_one(
        {"id": order_id},
        {
            "$set": {
                "status": "completed"
            }
        }
    )

    # CLEAR CART ONLY NOW
    await db.carts.delete_one({
        "user_id": current_user.id
    })

    return {
        "success": True,
        "message": "Payment verified"
    }

# =========================
# NFTS
# =========================

@api_router.post("/nft/verify-wallet")
async def verify_wallet(
    request: WalletVerify,
    current_user: User = Depends(get_current_user)
):
    if not verify_ton_proof(request.wallet_address, request.proof):
        raise HTTPException(status_code=401, detail="Invalid TON wallet proof")
    await db.users.update_one(
        {"id": current_user.id},
        {"$set": {"wallet_address": request.wallet_address, "wallet_verified": True}}
    )
    return {"success": True, "wallet_address": request.wallet_address, "wallet_verified": True}


@api_router.post("/nft/mint-genesis")
async def mint_genesis(current_user: User = Depends(get_current_user)):
    user = await db.users.find_one({"id": current_user.id}, {"_id": 0})
    if not user or not user.get("wallet_verified") or not user.get("wallet_address"):
        raise HTTPException(status_code=400, detail="Wallet has not been verified")

    existing = await db.nfts.find_one(
        {"nft_type": "GENESIS_SBT", "owner_wallet": user["wallet_address"]}
    )
    if existing and existing.get("mint_status") in ("MINTED", "PENDING", "PROCESSING"):
        return existing

    nft = NFT(
        id=existing["id"] if existing else str(uuid.uuid4()),
        nft_type="GENESIS_SBT",
        owner_wallet=user["wallet_address"],
        mint_status="PENDING",
        idempotency_key=f"genesis:{user['wallet_address']}",
        metadata={
            "name": "Thruster Genesis SBT",
            "description": "Soulbound Genesis membership for a verified Thruster user.",
            "attributes": [
                {"trait_type": "Brand", "value": "Thruster"},
                {"trait_type": "Genesis", "value": "Membership"},
                {"trait_type": "NFT Type", "value": "Soulbound"}
            ]
        }
    )
    nft.metadata_uri = await pin_json_metadata(nft.metadata)
    doc = nft.model_dump()
    doc["created_at"] = datetime.now(timezone.utc)
    doc["mint_status"] = "PENDING"
    await db.nfts.update_one(
        {"nft_type": "GENESIS_SBT", "owner_wallet": user["wallet_address"]},
        {"$setOnInsert": doc},
        upsert=True
    )
    stored = await db.nfts.find_one({"nft_type": "GENESIS_SBT", "owner_wallet": user["wallet_address"]}, {"_id": 0})
    await db.nfts.update_one({"id": stored["id"]}, {"$set": {"mint_status": "PROCESSING"}})
    try:
        result = await submit_mint_job({
            "kind": "GENESIS_SBT",
            "ownerWallet": user["wallet_address"],
            "metadataUri": nft.metadata_uri,
            "idempotencyKey": nft.idempotency_key,
            "nftId": nft.id
        })
        await db.nfts.update_one({"id": nft.id}, {"$set": {
            "collection_address": result.get("collectionAddress"),
            "nft_item_address": result.get("nftItemAddress"),
            "nft_index": result.get("nftIndex"),
            "transaction_hash": result.get("transactionHash"),
            "mint_status": "MINTED" if result.get("minted") else "PENDING"
        }})
        await db.users.update_one({"id": current_user.id}, {"$set": {
            "genesis_sbt_minted": True,
            "genesis_sbt_address": result.get("nftItemAddress")
        }})
    except Exception as exc:
        await db.nfts.update_one({"id": nft.id}, {"$set": {"mint_status": "FAILED", "error": str(exc)}})
        logger.error("Genesis mint failed: %s", exc)
        raise
    return await db.nfts.find_one({"id": nft.id}, {"_id": 0})


@api_router.post("/nft/mint-product")
async def mint_product(
    request: MintProductRequest,
    current_user: User = Depends(get_current_user)
):
    key = request.idempotency_key or f"product:{request.order_id}"
    existing = await db.nfts.find_one({"idempotency_key": key}, {"_id": 0})
    if existing and existing.get("mint_status") in ("MINTED", "PENDING", "PROCESSING"):
        return existing

    order = await db.orders.find_one({"id": request.order_id}, {"_id": 0})
    payment = await db.payments.find_one({"order_id": request.order_id}, {"_id": 0})
    if not order or order.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    if not payment or payment.get("status") not in ("completed", "finished", "confirmed"):
        raise HTTPException(status_code=409, detail="Payment is not confirmed")
    if not current_user.wallet_address:
        raise HTTPException(status_code=400, detail="Wallet is not connected")

    nft = NFT(
        id=existing["id"] if existing else str(uuid.uuid4()),
        nft_type="PRODUCT_NFT",
        owner_wallet=current_user.wallet_address,
        mint_status="PENDING",
        order_id=request.order_id,
        idempotency_key=key,
        metadata={
            "name": "Thruster Product NFT",
            "description": "Authentic digital ownership certificate for a Thruster purchase.",
            "attributes": [
                {"trait_type": "Product", "value": order["items"][0]["name"] if order["items"] else "Thruster Product"},
                {"trait_type": "Brand", "value": "Thruster"},
                {"trait_type": "Order ID", "value": request.order_id},
                {"trait_type": "NFT Type", "value": "Transferable"}
            ]
        }
    )
    nft.metadata_uri = await pin_json_metadata(nft.metadata)
    doc = nft.model_dump()
    doc["created_at"] = datetime.now(timezone.utc)
    await db.nfts.update_one(
        {"idempotency_key": key},
        {"$setOnInsert": doc, "$set": {"mint_status": "PENDING"}},
        upsert=True
    )
    await db.nfts.update_one({"id": nft.id}, {"$set": {"mint_status": "PROCESSING"}})
    try:
        result = await submit_mint_job({
            "kind": "PRODUCT_NFT",
            "ownerWallet": current_user.wallet_address,
            "metadataUri": nft.metadata_uri,
            "idempotencyKey": key,
            "nftId": nft.id
        })
        await db.nfts.update_one({"id": nft.id}, {"$set": {
            "collection_address": result.get("collectionAddress"),
            "nft_item_address": result.get("nftItemAddress"),
            "nft_index": result.get("nftIndex"),
            "transaction_hash": result.get("transactionHash"),
            "mint_status": "MINTED" if result.get("minted") else "PENDING"
        }})
    except Exception as exc:
        await db.nfts.update_one({"id": nft.id}, {"$set": {"mint_status": "FAILED", "error": str(exc)}})
        raise
    return await db.nfts.find_one({"id": nft.id}, {"_id": 0})


@api_router.post("/nft/mint-hotel")
async def mint_hotel(
    request: MintHotelRequest,
    current_user: User = Depends(get_current_user)
):
    key = request.idempotency_key or f"hotel:{request.booking_id}"
    existing = await db.nfts.find_one({"idempotency_key": key}, {"_id": 0})
    if existing and existing.get("mint_status") in ("MINTED", "PENDING", "PROCESSING"):
        return existing

    order = await db.orders.find_one({"id": request.booking_id}, {"_id": 0})
    payment = await db.payments.find_one({"order_id": request.booking_id}, {"_id": 0})
    if not order or order.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    if not payment or payment.get("status") not in ("completed", "finished", "confirmed"):
        raise HTTPException(status_code=409, detail="Booking payment is not confirmed")
    if order.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Booking is not confirmed")

    details = order.get("booking_details", {})
    nft = NFT(
        id=existing["id"] if existing else str(uuid.uuid4()),
        nft_type="HOTEL_BOOKING_NFT",
        owner_wallet=current_user.wallet_address,
        mint_status="PENDING",
        booking_id=request.booking_id,
        idempotency_key=key,
        metadata={
            "name": "Thruster Hotel Booking NFT",
            "description": "Digital booking ownership certificate issued by Thruster.",
            "attributes": [
                {"trait_type": "Hotel", "value": details.get("hotel_name", "")},
                {"trait_type": "Booking ID", "value": request.booking_id},
                {"trait_type": "Check In", "value": details.get("check_in", "")},
                {"trait_type": "Check Out", "value": details.get("check_out", "")},
                {"trait_type": "Booking Status", "value": "Confirmed"},
                {"trait_type": "NFT Type", "value": "Transferable"}
            ]
        }
    )
    nft.metadata_uri = await pin_json_metadata(nft.metadata)
    doc = nft.model_dump()
    doc["created_at"] = datetime.now(timezone.utc)
    await db.nfts.update_one(
        {"idempotency_key": key},
        {"$setOnInsert": doc, "$set": {"mint_status": "PENDING"}},
        upsert=True
    )
    await db.nfts.update_one({"id": nft.id}, {"$set": {"mint_status": "PROCESSING"}})
    try:
        result = await submit_mint_job({
            "kind": "HOTEL_BOOKING_NFT",
            "ownerWallet": current_user.wallet_address,
            "metadataUri": nft.metadata_uri,
            "idempotencyKey": key,
            "nftId": nft.id
        })
        await db.nfts.update_one({"id": nft.id}, {"$set": {
            "collection_address": result.get("collectionAddress"),
            "nft_item_address": result.get("nftItemAddress"),
            "nft_index": result.get("nftIndex"),
            "transaction_hash": result.get("transactionHash"),
            "mint_status": "MINTED" if result.get("minted") else "PENDING"
        }})
    except Exception as exc:
        await db.nfts.update_one({"id": nft.id}, {"$set": {"mint_status": "FAILED", "error": str(exc)}})
        raise
    return await db.nfts.find_one({"id": nft.id}, {"_id": 0})


@api_router.get("/nft/my-nfts")
@api_router.get("/nfts")
async def get_nfts(current_user: User = Depends(get_current_user)):
    return await db.nfts.find(
        {"owner_wallet": current_user.wallet_address},
        {"_id": 0}
    ).to_list(100)


@api_router.get("/nft/{nft_id}")
async def get_nft(nft_id: str, current_user: User = Depends(get_current_user)):
    nft = await db.nfts.find_one({"id": nft_id}, {"_id": 0})
    if not nft or nft.get("owner_wallet") != current_user.wallet_address:
        raise HTTPException(status_code=404, detail="NFT not found")
    return nft


@api_router.get("/nft/verify/{nft_address}")
async def verify_nft(nft_address: str, current_user: User = Depends(get_current_user)):
    nft = await db.nfts.find_one({"nft_item_address": nft_address}, {"_id": 0})
    return {
        "verified": bool(nft),
        "nft": nft if nft else None,
        "soulbound": nft.get("nft_type") == "GENESIS_SBT" if nft else False
    }


@api_router.post("/nft/webhook")
async def nft_webhook(request: Request):
    raw = await request.body()
    signature = request.headers.get("x-thruster-signature", "")
    secret = os.getenv("NFT_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(status_code=503, detail="Webhook secret is not configured")
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid NFT webhook signature")
    payload = json.loads(raw)
    nft_id = payload.get("nftId")
    if not nft_id:
        raise HTTPException(status_code=400, detail="nftId is required")
    update = {
        "mint_status": payload.get("mintStatus", "FAILED").upper(),
        "nft_item_address": payload.get("nftItemAddress"),
        "nft_index": payload.get("nftIndex"),
        "transaction_hash": payload.get("transactionHash"),
        "collection_address": payload.get("collectionAddress")
    }
    await db.nfts.update_one({"id": nft_id}, {"$set": {k: v for k, v in update.items() if v is not None}})
    return {"success": True}


# =========================
# REWARDS
# =========================

@api_router.get("/rewards")
async def get_rewards(
    current_user: User = Depends(get_current_user)
):

    rewards = await db.rewards.find(
        {"user_id": current_user.id},
        {"_id": 0}
    ).to_list(100)

    total = sum(
        r.get("amount", 0)
        for r in rewards
        if r.get("status") == "completed"
    )

    return {
        "rewards": rewards,
        "total": total
    }


# =========================
# ADMIN
# =========================

@api_router.get("/admin/stats")
async def get_admin_stats(
    current_user: User = Depends(get_current_user)
):

    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )

    return {
        "total_users":
            await db.users.count_documents({}),

        "total_orders":
            await db.orders.count_documents({}),

        "total_products":
            await db.products.count_documents({}),

        "pending_orders":
            await db.orders.count_documents({
                "status": "pending"
            })
    }


# =========================
# ROOT APP ROUTE
# =========================

@app.get("/")
async def home():
    return {
        "message": "Thruster Backend Running 🚀"
    }
# ROOT
# =========================

@api_router.get("/")
async def root():
    return {
        "message": "Thruster API",
        "status": "online"
    }


# =========================
# STARTUP
# =========================

@app.on_event("startup")
async def startup_db():

    await db.users.create_index(
        "email",
        unique=True
    )

    await db.orders.create_index(
        "user_id"
    )

    await db.payments.create_index(
        "payment_provider_id"
    )

    await db.nfts.create_index(
        "owner_address"
    )
    await db.nfts.create_index(
        "owner_wallet"
    )
    await db.nfts.create_index(
        "idempotency_key",
        unique=True,
        sparse=True
    )
    await db.nfts.create_index(
        [("nft_type", 1), ("owner_wallet", 1)],
        unique=True,
        partialFilterExpression={"nft_type": "GENESIS_SBT"}
    )

    logger.info("Database indexes created")


# =========================
# SHUTDOWN
# =========================

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()


# =========================
# ROUTER
# =========================

app.include_router(api_router)

# =========================
# CORS
# =========================

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=[
        "https://ecommerce-dapp-i9u9.vercel.app",
        "https://www.thruster.in",
        "http://localhost:3000",
        "http://localhost:19006"
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)
