from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field, EmailStr, ConfigDict, field_validator
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, timedelta
import asyncio
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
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
import secrets
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import id_token as google_id_token
from payment_handler import CashfreePayment, NOWPaymentsHandler
from nft_security import verify_ton_proof
from pymongo.errors import DuplicateKeyError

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
    password: str = Field(min_length=6, max_length=72)
    wallet_address: Optional[str] = None

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, password: str) -> str:
        if len(password.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return password


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(max_length=72)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, password: str) -> str:
        if len(password.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return password


class GoogleLoginRequest(BaseModel):
    credential: str = Field(min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1)
    password: str = Field(min_length=6, max_length=72)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, password: str) -> str:
        if len(password.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return password


class WalletUpdate(BaseModel):
    wallet_address: str


class CartQuantityRequest(BaseModel):
    quantity: int = Field(ge=1)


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
    quantity: int = Field(default=1, ge=1)
    size: Optional[str] = None
    color: Optional[str] = None


class CartMergeRequest(BaseModel):
    guest_cart_id: str = Field(min_length=8, max_length=128)
    items: List[CartItem] = Field(max_length=100)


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
    pay_currency: Optional[str] = None
    price_currency: Optional[str] = None
    payin_extra_id: Optional[str] = None
    payment_session_id: Optional[str] = None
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


async def get_wallet_public_key(wallet_address: str) -> str:
    ton_api_url = os.getenv("TON_API_URL", "https://tonapi.io").rstrip("/")
    headers = {}
    if os.getenv("TON_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['TON_API_KEY']}"
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(
            f"{ton_api_url}/v2/accounts/{wallet_address}",
            headers=headers
        )
        response.raise_for_status()
        public_key = response.json().get("public_key")
        if not public_key:
            raise HTTPException(status_code=422, detail="TON account has no verifiable wallet public key")
        return public_key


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


async def mint_order_nft(order_id: str, nft_type: str) -> Dict[str, Any]:
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    payment = await db.payments.find_one({"order_id": order_id}, {"_id": 0})
    if not payment or payment.get("status") not in ("completed", "finished", "confirmed"):
        raise HTTPException(status_code=409, detail="Payment is not confirmed")
    if nft_type == "HOTEL_BOOKING_NFT" and order.get("booking_status") != "confirmed":
        raise HTTPException(status_code=409, detail="Hotel provider has not confirmed this booking")
    if nft_type == "PRODUCT_NFT" and any(
        item.get("item_type") == "hotel_booking" for item in order.get("items", [])
    ):
        raise HTTPException(status_code=409, detail="Hotel bookings cannot receive product NFTs")

    user = await db.users.find_one({"id": order["user_id"]}, {"_id": 0})
    if not user or not user.get("wallet_verified") or not user.get("wallet_address"):
        raise HTTPException(status_code=409, detail="A verified TON wallet is required")

    key_prefix = "hotel" if nft_type == "HOTEL_BOOKING_NFT" else "product"
    idempotency_key = f"{key_prefix}:{order_id}"
    existing = await db.nfts.find_one({"idempotency_key": idempotency_key}, {"_id": 0})
    if existing and existing.get("mint_status") in ("MINTED", "PENDING", "PROCESSING"):
        return existing

    image_uri = os.getenv("NFT_DEFAULT_IMAGE_URI")
    if nft_type == "PRODUCT_NFT":
        first_item = (order.get("items") or [{}])[0]
        product = await db.products.find_one({"id": first_item.get("item_id")}, {"_id": 0})
        images = product.get("images", []) if product else []
        if images and (images[0].startswith("ipfs://") or images[0].startswith("https://")):
            image_uri = images[0]
        metadata = {
            "name": "Thruster Product NFT",
            "description": "Authentic digital ownership certificate for a Thruster purchase.",
            "attributes": [
                {"trait_type": "Product", "value": first_item.get("name", "Thruster Product")},
                {"trait_type": "Brand", "value": "Thruster"},
                {"trait_type": "Order ID", "value": order_id},
                {"trait_type": "Size", "value": first_item.get("size") or "Not specified"},
                {"trait_type": "Color", "value": first_item.get("color") or "Not specified"},
                {"trait_type": "NFT Type", "value": "Transferable"}
            ]
        }
    elif nft_type == "HOTEL_BOOKING_NFT":
        details = order.get("booking_details", {})
        hotel_image = details.get("hotel_image")
        if hotel_image and (hotel_image.startswith("ipfs://") or hotel_image.startswith("https://")):
            image_uri = hotel_image
        metadata = {
            "name": "Thruster Hotel Booking NFT",
            "description": "Digital booking ownership certificate issued by Thruster.",
            "attributes": [
                {"trait_type": "Hotel", "value": details.get("hotel_name", "")},
                {"trait_type": "Booking ID", "value": order_id},
                {"trait_type": "Check In", "value": details.get("check_in", "")},
                {"trait_type": "Check Out", "value": details.get("check_out", "")},
                {"trait_type": "Booking Status", "value": "Confirmed"},
                {"trait_type": "NFT Type", "value": "Transferable"}
            ]
        }
    else:
        raise HTTPException(status_code=400, detail="Unsupported order NFT type")

    if not image_uri:
        raise HTTPException(status_code=503, detail="Configure NFT_DEFAULT_IMAGE_URI or a public IPFS image")
    metadata["image"] = image_uri
    metadata_uri = await pin_json_metadata(metadata)

    nft = NFT(
        id=existing["id"] if existing else str(uuid.uuid4()),
        nft_type=nft_type,
        owner_wallet=user["wallet_address"],
        metadata=metadata,
        metadata_uri=metadata_uri,
        mint_status="PENDING",
        order_id=order_id if nft_type == "PRODUCT_NFT" else None,
        booking_id=order_id if nft_type == "HOTEL_BOOKING_NFT" else None,
        idempotency_key=idempotency_key
    )
    nft_doc = nft.model_dump()
    nft_doc["created_at"] = datetime.now(timezone.utc)
    try:
        await db.nfts.update_one(
            {"idempotency_key": idempotency_key},
            {
                "$setOnInsert": nft_doc,
                "$set": {
                    "owner_wallet": user["wallet_address"],
                    "metadata": metadata,
                    "metadata_uri": metadata_uri,
                    "updated_at": datetime.now(timezone.utc)
                }
            },
            upsert=True
        )
    except DuplicateKeyError:
        pass
    stored = await db.nfts.find_one({"idempotency_key": idempotency_key}, {"_id": 0})
    if stored.get("mint_status") in ("MINTED", "PENDING", "PROCESSING"):
        return stored

    claimed = await db.nfts.update_one(
        {"id": stored["id"], "mint_status": {"$in": ["FAILED", "PENDING"]}},
        {"$set": {"mint_status": "PROCESSING", "updated_at": datetime.now(timezone.utc)}}
    )
    if claimed.modified_count != 1:
        return await db.nfts.find_one({"id": stored["id"]}, {"_id": 0})

    try:
        result = await submit_mint_job({
            "kind": nft_type,
            "ownerWallet": user["wallet_address"],
            "metadataUri": metadata_uri,
            "idempotencyKey": idempotency_key,
            "nftId": stored["id"]
        })
        await db.nfts.update_one({"id": stored["id"]}, {"$set": {
            "collection_address": result.get("collectionAddress"),
            "nft_item_address": result.get("nftItemAddress"),
            "nft_index": result.get("nftIndex"),
            "transaction_hash": result.get("transactionHash"),
            "tx_hash": result.get("transactionHash"),
            "mint_status": result.get("status", "PENDING").upper()
        }})
    except Exception as exc:
        await db.nfts.update_one({"id": stored["id"]}, {"$set": {
            "mint_status": "FAILED",
            "error": str(exc),
            "updated_at": datetime.now(timezone.utc)
        }})
        raise
    return await db.nfts.find_one({"id": stored["id"]}, {"_id": 0})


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


async def send_password_reset_email(user_email: str, reset_url: str):
    await asyncio.to_thread(
        resend.Emails.send,
        {
            "from": "Thruster <info@thruster.in>",
            "to": [user_email],
            "subject": "Reset your Thruster password",
            "html": (
                "<div style=\"font-family:Arial;padding:30px;background:#f8f9fb;\">"
                "<div style=\"max-width:650px;margin:auto;background:white;padding:40px;"
                "border-radius:14px;\">"
                "<h1>Reset your password</h1>"
                "<p>Use the link below to choose a new password. This link expires in one hour.</p>"
                f"<a href=\"{reset_url}\" style=\"display:inline-block;margin-top:20px;"
                "background:#111;color:white;padding:14px 28px;border-radius:10px;"
                "text-decoration:none;font-weight:bold;\">Reset password</a>"
                "<p>If you did not request this, you can ignore this email.</p>"
                "</div></div>"
            ),
        },
    )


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
    email = str(user_data.email).lower()

    existing = await db.users.find_one({
        "email": email
    })

    if existing:
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )

    user = User(
        email=email,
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
        {"email": str(credentials.email).lower()},
        {"_id": 0}
    )

    if not user_data:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    password_hash = user_data.get("password_hash")
    if not password_hash or not verify_password(credentials.password, password_hash):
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


@api_router.post("/auth/google")
async def google_login(credentials: GoogleLoginRequest):
    google_client_id = os.getenv("GOOGLE_CLIENT_ID")
    if not google_client_id:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")

    try:
        google_user = google_id_token.verify_oauth2_token(
            credentials.credential,
            GoogleAuthRequest(),
            google_client_id,
        )
    except (ValueError, GoogleAuthError):
        raise HTTPException(status_code=401, detail="Invalid Google credential")

    email = google_user.get("email")
    google_sub = google_user.get("sub")
    if not email or not google_sub or google_user.get("email_verified") is not True:
        raise HTTPException(status_code=401, detail="Google account email is not verified")

    email = email.lower()
    user_data = await db.users.find_one({"google_sub": google_sub}, {"_id": 0})
    if not user_data:
        user_data = await db.users.find_one({"email": email}, {"_id": 0})

    if user_data:
        existing_google_sub = user_data.get("google_sub")
        if existing_google_sub != google_sub:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists. Sign in with your password.",
            )
    else:
        user = User(email=email)
        user_data = user.model_dump()
        user_data.update({"google_sub": google_sub, "password_hash": None})
        try:
            await db.users.insert_one(user_data)
        except DuplicateKeyError:
            user_data = await db.users.find_one({"google_sub": google_sub}, {"_id": 0})
            if not user_data:
                raise HTTPException(status_code=409, detail="Unable to create Google account")

    token = create_access_token({
        "sub": user_data["id"],
        "email": user_data["email"],
    })
    return {"token": token, "user": User(**user_data)}


@api_router.post("/auth/forgot-password")
async def forgot_password(request: ForgotPasswordRequest):
    generic_response = {
        "message": "If an account exists for that email, a password reset link will be sent."
    }
    if not os.getenv("RESEND_API_KEY"):
        raise HTTPException(status_code=503, detail="Password reset email is not configured")

    user_data = await db.users.find_one({"email": str(request.email).lower()}, {"_id": 0})
    if not user_data:
        return generic_response

    now = datetime.now(timezone.utc)
    recent_request = await db.password_reset_tokens.find_one({
        "user_id": user_data["id"],
        "created_at": {"$gt": now - timedelta(minutes=1)},
    })
    if recent_request:
        return generic_response

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    await db.password_reset_tokens.delete_many({"user_id": user_data["id"]})
    await db.password_reset_tokens.insert_one({
        "user_id": user_data["id"],
        "token_hash": token_hash,
        "created_at": now,
        "expires_at": now + timedelta(hours=1),
    })

    frontend_url = os.getenv("FRONTEND_URL", "https://www.thruster.in").rstrip("/")
    reset_url = f"{frontend_url}/reset-password?token={raw_token}"
    try:
        await send_password_reset_email(user_data["email"], reset_url)
    except Exception:
        await db.password_reset_tokens.delete_one({"token_hash": token_hash})
        logger.exception("Could not send password reset email")

    return generic_response


@api_router.post("/auth/reset-password")
async def reset_password(request: ResetPasswordRequest):
    token_hash = hashlib.sha256(request.token.encode("utf-8")).hexdigest()
    reset_record = await db.password_reset_tokens.find_one_and_delete({
        "token_hash": token_hash,
        "expires_at": {"$gt": datetime.now(timezone.utc)},
    })
    if not reset_record:
        raise HTTPException(status_code=400, detail="Reset link is invalid or has expired")

    result = await db.users.update_one(
        {"id": reset_record["user_id"]},
        {"$set": {"password_hash": hash_password(request.password)}},
    )
    if result.matched_count != 1:
        raise HTTPException(status_code=400, detail="Reset link is invalid or has expired")

    await db.password_reset_tokens.delete_many({"user_id": reset_record["user_id"]})
    return {"message": "Password reset successful"}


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
    if not current_user.wallet_verified or current_user.wallet_address != wallet_data.wallet_address:
        raise HTTPException(
            status_code=400,
            detail="Wallet ownership must be verified with TON Connect proof"
        )
    return {"message": "Wallet verified"}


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
            if (
                i["item_id"] == item.item_id
                and i.get("item_type") == item.item_type
                and i.get("size") == item.size
                and i.get("color") == item.color
            )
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


@api_router.post("/cart/merge")
async def merge_guest_cart(
    request: CartMergeRequest,
    current_user: User = Depends(get_current_user),
):
    cart = await db.carts.find_one(
        {"user_id": current_user.id},
        {"_id": 0},
    ) or {"user_id": current_user.id, "items": [], "merged_guest_cart_ids": []}

    if request.guest_cart_id in cart.get("merged_guest_cart_ids", []):
        return cart

    merged_items = cart.get("items", [])
    for guest_item in request.items:
        item_data = guest_item.model_dump()
        existing_item = next(
            (
                item for item in merged_items
                if (
                    item.get("item_id") == item_data["item_id"]
                    and item.get("item_type") == item_data["item_type"]
                    and item.get("size") == item_data.get("size")
                    and item.get("color") == item_data.get("color")
                )
            ),
            None,
        )
        if existing_item:
            existing_item["quantity"] += item_data["quantity"]
        else:
            merged_items.append(item_data)

    await db.carts.update_one(
        {"user_id": current_user.id},
        {
            "$set": {"items": merged_items},
            "$addToSet": {"merged_guest_cart_ids": request.guest_cart_id},
            "$setOnInsert": {"user_id": current_user.id},
        },
        upsert=True,
    )
    return await db.carts.find_one(
        {"user_id": current_user.id},
        {"_id": 0},
    )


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


@api_router.patch("/cart/{item_id}/quantity")
async def update_cart_quantity(
    item_id: str,
    quantity_data: CartQuantityRequest,
    current_user: User = Depends(get_current_user),
):
    result = await db.carts.update_one(
        {
            "user_id": current_user.id,
            "items.item_id": item_id,
        },
        {"$set": {"items.$.quantity": quantity_data.quantity}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Cart item not found")

    return await db.carts.find_one(
        {"user_id": current_user.id},
        {"_id": 0},
    )


@api_router.delete("/cart")
async def clear_cart(current_user: User = Depends(get_current_user)):
    await db.carts.delete_one({"user_id": current_user.id})
    return {"user_id": current_user.id, "items": []}


@api_router.delete("/cart/{item_id}")
async def remove_from_cart(
    item_id: str,
    current_user: User = Depends(get_current_user),
):
    await db.carts.update_one(
        {"user_id": current_user.id},
        {"$pull": {"items": {"item_id": item_id}}},
    )
    return await db.carts.find_one(
        {"user_id": current_user.id},
        {"_id": 0},
    ) or {"user_id": current_user.id, "items": []}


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
    order_doc["booking_status"] = "pending"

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
    order = await db.orders.find_one({"id": payment["order_id"]}, {"_id": 0})
    if not order or order.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Payment not found")

    return payment

# =========================
# CASHFREE PAYMENT
# =========================


def payment_amount_inr(order: Dict[str, Any]) -> Decimal:
    try:
        amount = Decimal(str(order["total"])).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )
    except (KeyError, InvalidOperation, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Order total is invalid")
    if not amount.is_finite() or amount <= 0:
        raise HTTPException(status_code=400, detail="Order total must be greater than zero")
    return amount


def provider_amount_matches(actual: Any, expected: Any) -> bool:
    try:
        actual_amount = Decimal(str(actual))
        expected_amount = Decimal(str(expected))
    except (InvalidOperation, TypeError, ValueError):
        return False
    return (
        actual_amount.is_finite()
        and expected_amount.is_finite()
        and abs(actual_amount - expected_amount) <= Decimal("0.01")
    )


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
    if order.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.get("status") == "completed":
        raise HTTPException(status_code=409, detail="Order has already been paid")
    amount = payment_amount_inr(order)
    cashfree_order_id = f"thruster_{uuid.uuid4().hex[:12]}"

    try:
        handler = CashfreePayment()
        data = await handler.create_order({
            "order_id": cashfree_order_id,
            "amount": amount,
            "user_id": current_user.id,
            "customer_email": current_user.email,
            "customer_phone": (
                order.get("shipping_address", {}) or {}
            ).get("phone"),
            "return_url": (
                f"{os.getenv('FRONTEND_URL', 'https://www.thruster.in').rstrip('/')}"
                f"/payment-success?order_id={order_id}"
            )
        })
        payment_session_id = data.get("payment_session_id")
        if not payment_session_id:
            logger.error("Cashfree response did not contain a payment session")
            raise HTTPException(status_code=502, detail="Cashfree did not create a payment session")

        payment = Payment(
            order_id=order_id,
            amount=float(amount),
            currency="INR",
            price_currency="INR",
            method="cashfree",
            status="pending",
            payment_provider_id=cashfree_order_id,
            payment_session_id=payment_session_id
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
            "payment_session_id": payment_session_id,
            "cf_order_id": data.get("cf_order_id"),
            "mode": handler.env
        }

    except HTTPException as e:
        raise e

    except (RuntimeError, ValueError) as exc:
        logger.error("Cashfree is not configured: %s", exc)
        raise HTTPException(status_code=503, detail="Cashfree payment is not configured")
    except Exception as exc:
        logger.exception("Cashfree order creation failed")
        raise HTTPException(status_code=502, detail="Cashfree could not create the payment")
  
# =========================
# NOWPAYMENTS CRYPTO PAYMENT
# =========================

NOWPAYMENTS_CURRENCIES = {
    "ton",
    "bnbbsc",
    "usdtton",
    "usdttrc20",
    "usdtbsc",
    "btc",
    "eth",
    "sol"
}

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
    if order.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("status") == "completed":
        raise HTTPException(status_code=409, detail="Order has already been paid")

    pay_currency = pay_currency.lower()
    if pay_currency not in NOWPAYMENTS_CURRENCIES:
        raise HTTPException(status_code=422, detail="Unsupported cryptocurrency or network")
    amount = payment_amount_inr(order)

    try:
        data = await NOWPaymentsHandler().create_payment({
            "amount": amount,
            "price_currency": "inr",
            "pay_currency": pay_currency,
            "order_id": order_id,
            "description": "Thruster Order Payment"
        })
        if not data.get("payment_id") or not data.get("pay_amount"):
            logger.error("NOWPayments response omitted required payment details")
            raise HTTPException(status_code=502, detail="NOWPayments returned incomplete payment details")

        payment = Payment(
            order_id=order_id,
            amount=float(amount),
            currency="INR",
            price_currency="INR",
            pay_currency=pay_currency,
            method="nowpayments",
            status="pending",
            payment_provider_id=str(data["payment_id"]),
            pay_address=data.get("pay_address"),
            pay_amount=float(data["pay_amount"]),
            payin_extra_id=data.get("payin_extra_id")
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
            "payin_extra_id": data.get("payin_extra_id"),
            "currency": "INR",
            "pay_currency": pay_currency,
            "price_currency": "INR",
            "amount": float(amount),
            "order_id": order_id
        }

    except HTTPException:
        raise
    except RuntimeError as exc:
        logger.error("NOWPayments is not configured: %s", exc)
        raise HTTPException(status_code=503, detail="NOWPayments is not configured")
    except httpx.HTTPStatusError as exc:
        logger.error("NOWPayments rejected payment creation with HTTP %s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="NOWPayments could not create the payment")
    except Exception as e:
        logger.exception("NOWPayments payment creation failed")
        raise HTTPException(
            status_code=502,
            detail="NOWPayments could not create the payment"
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

    payment = None
    if order.get("payment_id"):
        payment = await db.payments.find_one({"id": order["payment_id"]}, {"_id": 0})
    if not payment:
        payment = await db.payments.find_one(
            {"order_id": order_id},
            {"_id": 0},
            sort=[("created_at", -1)]
        )

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    if order.get("user_id") != current_user.id:
        raise HTTPException(status_code=403, detail="Payment does not belong to this user")
    if payment.get("status") == "completed" and order.get("status") == "completed":
        return {"success": True, "message": "Payment already confirmed"}

    provider_data = {}
    try:
        if payment.get("method") == "cashfree":
            provider_data = await CashfreePayment().get_order_status(
                payment.get("payment_provider_id")
            )
        elif payment.get("method") == "nowpayments":
            provider_data = await NOWPaymentsHandler().get_payment_status(
                payment.get("payment_provider_id")
            )
    except Exception as exc:
        logger.error("Payment provider verification failed: %s", exc)
        raise HTTPException(status_code=502, detail="Payment provider could not verify status")

    provider_status = str(
        provider_data.get("order_status") or provider_data.get("payment_status") or ""
    ).lower()
    confirmed = provider_status in ("paid", "success", "finished")
    if not confirmed:
        await db.payments.update_one({"id": payment["id"]}, {"$set": {"status": provider_status or "pending"}})
        raise HTTPException(status_code=409, detail="Payment is not confirmed")

    if payment.get("method") == "cashfree":
        provider_amount = provider_data.get("order_amount")
        provider_currency = str(provider_data.get("order_currency", "")).upper()
    else:
        provider_amount = provider_data.get("price_amount")
        provider_currency = str(provider_data.get("price_currency", "")).upper()
    if (
        provider_amount is None
        or not provider_amount_matches(provider_amount, payment["amount"])
        or provider_currency != str(payment.get("price_currency") or payment.get("currency")).upper()
    ):
        raise HTTPException(status_code=409, detail="Provider payment amount or currency does not match the order")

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
    try:
        await mint_eligible_order_nft(order_id, order)
    except Exception as exc:
        logger.error("Paid order NFT mint will need retry for %s: %s", order_id, exc)

    return {
        "success": True,
        "message": "Payment verified"
    }


async def mint_eligible_order_nft(order_id: str, order: Optional[Dict[str, Any]] = None):
    if order is None:
        order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    is_hotel_booking = any(
        item.get("item_type") == "hotel_booking" for item in order.get("items", [])
    )
    if is_hotel_booking:
        if order.get("booking_status") != "confirmed":
            return None
        return await mint_order_nft(order_id, "HOTEL_BOOKING_NFT")
    return await mint_order_nft(order_id, "PRODUCT_NFT")


async def apply_confirmed_payment(payment: Dict[str, Any], transaction_hash: Optional[str] = None):
    order_id = payment["order_id"]
    await db.payments.update_one(
        {"id": payment["id"]},
        {"$set": {
            "status": "completed",
            "tx_hash": transaction_hash or payment.get("tx_hash"),
            "updated_at": datetime.now(timezone.utc)
        }}
    )
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Payment order not found")
    await db.orders.update_one(
        {"id": order_id},
        {"$set": {"status": "completed", "paid_at": datetime.now(timezone.utc)}}
    )
    await db.carts.delete_one({"user_id": order["user_id"]})

    await mint_eligible_order_nft(order_id, order)


@api_router.post("/webhooks/cashfree")
async def cashfree_webhook(request: Request):
    raw_body = await request.body()
    timestamp = request.headers.get("x-webhook-timestamp", "")
    signature = request.headers.get("x-webhook-signature", "")
    if not timestamp or not signature or not CashfreePayment().verify_webhook_signature(
        timestamp, raw_body.decode("utf-8"), signature
    ):
        raise HTTPException(status_code=401, detail="Invalid Cashfree webhook signature")

    payload = json.loads(raw_body)
    event_data = payload.get("data", {})
    external_order_id = event_data.get("order", {}).get("order_id")
    payment_data = event_data.get("payment", {})
    if not external_order_id:
        raise HTTPException(status_code=400, detail="Cashfree order ID is missing")

    payment = await db.payments.find_one(
        {"payment_provider_id": external_order_id, "method": "cashfree"},
        {"_id": 0}
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    status = payment_data.get("payment_status")
    if payment.get("status") == "completed":
        return {"success": True, "status": "completed"}
    if status != "SUCCESS":
        await db.payments.update_one(
            {"id": payment["id"]},
            {"$set": {"status": str(status or "pending").lower()}}
        )
        return {"success": True, "status": status or "pending"}

    order_amount = payment_data.get("payment_amount") or event_data.get("order", {}).get("order_amount")
    order_currency = str(event_data.get("order", {}).get("order_currency", "")).upper()
    if (
        order_amount is None
        or not provider_amount_matches(order_amount, payment["amount"])
        or order_currency != str(payment.get("price_currency") or payment.get("currency")).upper()
    ):
        raise HTTPException(status_code=409, detail="Cashfree payment amount or currency does not match the order")
    await apply_confirmed_payment(payment, payment_data.get("cf_payment_id"))
    return {"success": True, "status": "completed"}


@api_router.post("/webhooks/nowpayments")
async def nowpayments_webhook(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("x-nowpayments-sig", "")
    if not signature or not NOWPaymentsHandler().verify_ipn_signature(
        raw_body.decode("utf-8"), signature
    ):
        raise HTTPException(status_code=401, detail="Invalid NOWPayments webhook signature")

    payload = json.loads(raw_body)
    payment_id = str(payload.get("payment_id", ""))
    payment = await db.payments.find_one(
        {"payment_provider_id": payment_id, "method": "nowpayments"},
        {"_id": 0}
    )
    if not payment or str(payload.get("order_id")) != payment["order_id"]:
        raise HTTPException(status_code=404, detail="Payment not found")

    provider_status = str(payload.get("payment_status", "")).lower()
    if payment.get("status") == "completed":
        return {"success": True, "status": "completed"}
    if provider_status != "finished":
        await db.payments.update_one(
            {"id": payment["id"]},
            {"$set": {"status": provider_status or "pending"}}
        )
        return {"success": True, "status": provider_status or "pending"}
    price_amount = payload.get("price_amount")
    price_currency = str(payload.get("price_currency", "")).upper()
    if (
        price_amount is None
        or not provider_amount_matches(price_amount, payment["amount"])
        or price_currency != str(payment.get("price_currency") or "USD").upper()
    ):
        raise HTTPException(status_code=409, detail="NOWPayments amount or currency does not match the order")
    await apply_confirmed_payment(payment, payload.get("payin_hash"))
    return {"success": True, "status": "completed"}


@api_router.post("/webhooks/hotel-booking")
async def hotel_booking_webhook(request: Request):
    raw_body = await request.body()
    secret = os.getenv("HOTEL_BOOKING_WEBHOOK_SECRET")
    signature = request.headers.get("x-thruster-signature", "")
    if not secret:
        raise HTTPException(status_code=503, detail="Hotel booking webhook is not configured")
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid hotel booking webhook signature")

    payload = json.loads(raw_body)
    booking_id = payload.get("booking_id")
    provider_status = str(payload.get("status", "")).lower()
    if not booking_id or provider_status not in ("confirmed", "rejected", "cancelled"):
        raise HTTPException(status_code=400, detail="Invalid booking confirmation event")
    order = await db.orders.find_one({"id": booking_id}, {"_id": 0})
    if not order or not any(
        item.get("item_type") == "hotel_booking" for item in order.get("items", [])
    ):
        raise HTTPException(status_code=404, detail="Hotel booking not found")

    await db.orders.update_one(
        {"id": booking_id},
        {"$set": {
            "booking_status": provider_status,
            "booking_provider_reference": payload.get("provider_reference"),
            "booking_status_updated_at": datetime.now(timezone.utc)
        }}
    )
    order["booking_status"] = provider_status
    if provider_status == "confirmed":
        payment = await db.payments.find_one({"order_id": booking_id}, {"_id": 0})
        if payment and payment.get("status") in ("completed", "finished", "confirmed"):
            await mint_eligible_order_nft(booking_id, order)
    return {"success": True, "booking_status": provider_status}

# =========================
# NFTS
# =========================

@api_router.post("/nft/verify-wallet")
async def verify_wallet(
    request: WalletVerify,
    current_user: User = Depends(get_current_user)
):
    challenge = await db.wallet_proof_challenges.find_one({
        "user_id": current_user.id,
        "payload": request.proof.get("payload"),
        "expires_at": {"$gt": datetime.now(timezone.utc)}
    })
    if not challenge:
        raise HTTPException(status_code=401, detail="Wallet proof challenge is missing, expired, or already used")

    domain = os.getenv("TON_CONNECT_DOMAIN")
    if not domain:
        raise HTTPException(status_code=503, detail="TON_CONNECT_DOMAIN is not configured")
    try:
        public_key = await get_wallet_public_key(request.wallet_address)
    except httpx.HTTPError as exc:
        logger.error("TON account public-key lookup failed: %s", exc)
        raise HTTPException(status_code=502, detail="Unable to verify TON wallet account")
    if not verify_ton_proof(
        request.wallet_address,
        request.proof,
        expected_public_key=public_key,
        expected_domain=domain
    ):
        raise HTTPException(status_code=401, detail="Invalid TON wallet proof")
    existing_owner = await db.users.find_one({
        "wallet_address": request.wallet_address,
        "id": {"$ne": current_user.id}
    })
    if existing_owner:
        raise HTTPException(status_code=409, detail="Wallet is already linked to another account")

    consumed = await db.wallet_proof_challenges.delete_one({
        "user_id": current_user.id,
        "payload": request.proof.get("payload")
    })
    if consumed.deleted_count != 1:
        raise HTTPException(status_code=409, detail="Wallet proof challenge has already been used")

    await db.users.update_one({"id": current_user.id}, {"$set": {
        "wallet_address": request.wallet_address,
        "wallet_verified": True
    }})
    return {"success": True, "wallet_address": request.wallet_address, "wallet_verified": True}


@api_router.post("/nft/wallet-proof-challenge")
async def wallet_proof_challenge(current_user: User = Depends(get_current_user)):
    payload = f"thruster-wallet-proof:{current_user.id}:{secrets.token_urlsafe(32)}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
    await db.wallet_proof_challenges.update_one(
        {"user_id": current_user.id},
        {"$set": {"payload": payload, "expires_at": expires_at}},
        upsert=True
    )
    return {"payload": payload, "expires_at": expires_at}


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
    order = await db.orders.find_one({"id": request.order_id}, {"_id": 0})
    if not order or order.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    if request.idempotency_key and request.idempotency_key != f"product:{request.order_id}":
        raise HTTPException(status_code=400, detail="Idempotency key does not match the order")
    return await mint_order_nft(request.order_id, "PRODUCT_NFT")


@api_router.post("/nft/mint-hotel")
async def mint_hotel(
    request: MintHotelRequest,
    current_user: User = Depends(get_current_user)
):
    order = await db.orders.find_one({"id": request.booking_id}, {"_id": 0})
    if not order or order.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    if request.idempotency_key and request.idempotency_key != f"hotel:{request.booking_id}":
        raise HTTPException(status_code=400, detail="Idempotency key does not match the booking")
    return await mint_order_nft(request.booking_id, "HOTEL_BOOKING_NFT")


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
    await db.users.create_index(
        "google_sub",
        unique=True,
        sparse=True,
    )
    await db.password_reset_tokens.create_index(
        "token_hash",
        unique=True,
    )
    await db.password_reset_tokens.create_index(
        "expires_at",
        expireAfterSeconds=0,
    )
    await db.carts.create_index("user_id")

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
