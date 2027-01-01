from app.models.abc_classification import (
    ABCClass,
    ABCScope,
    ABCTierSetting,
    MaterialCategoryABC,
    ProductCategoryABC,
)
from app.models.allocation_event import AllocationEvent, AllocationEventType
from app.models.asset import AssetFileType, AssetType, ProductAsset, ProductFileType
from app.models.attribute_value_code import ProductAttributeValueCode
from app.models.backup_settings import BackupSettings
from app.models.base import Base
from app.models.build import Build, BuildFailedConsumption
from app.models.colour import Colour
from app.models.general_settings import CurrencyCode, GeneralSettings
from app.models.kitting import (
    DefaultKittingMaterial,
    OrderKittingAllocation,
    OrderKittingOverride,
    ProductKittingMaterial,
    ProductVariantKittingMaterial,
)
from app.models.listing import Listing, ListingPlatform
from app.models.listing_profile import ListingProfile, ProductPlatformSettings
from app.models.order import Order, OrderLine, OrderStatus
from app.models.order_parcel import (
    OrderPostageCharge,
    OrderReplacementParcel,
    OrderReplacementParcelItem,
    PostageChargeSource,
    ReplacementParcelReason,
    ReplacementParcelSource,
)
from app.models.order_return import OrderLineReturn, ReturnDisposition, ReturnScope, ReturnSource
from app.models.order_substitution import OrderLineSubstitution
from app.models.pick_run import PickLineState, PickRun, PickRunLine, PickRunOrder
from app.models.location import (
    Location,
    PlacementEvent,
    PlacementEventKind,
    PutAwayOptOut,
    StockLimit,
    StockPlacement,
    TopUpSkip,
)
from app.models.manufacturer import Manufacturer
from app.models.material import (
    LegacyMaterialCategory,
    Material,
    MaterialAdjustment,
    MaterialAdjustmentMode,
    MaterialUnit,
)
from app.models.material_category import MaterialCategory
from app.models.material_unit import MaterialUnitRow
from app.models.material_substitute import MaterialSubstitute, MaterialSubstituteUsage
from app.models.material_type import MaterialType
from app.models.notification import (
    ALERT_TYPES,
    DEFAULT_IMMEDIATE_ALERT_TYPES,
    Notification,
    NotificationAlertState,
    NotificationCategory,
    NotificationDeliveryMode,
    NotificationSettings,
    NotificationTypeSettings,
    NotificationUrgency,
    SummaryFrequency,
)
from app.models.platform_api_usage import PlatformApiUsage
from app.models.platform_connection import PlatformConnection
from app.models.platform_credential import PlatformAppCredential, PlatformEnvironment
from app.models.platform_listing_push import ListingPushStatus, PlatformListingPush
from app.models.platform_sync_run import PlatformSyncRun, SyncRunMode, SyncRunStatus
from app.models.platform_fee import FeeBasis, MarginFeeConfig, MarginFeeSource, PlatformFeeComponent
from app.models.platform_limits import PlatformFieldLimit
from app.models.pricing import ProductPriceSnapshot
from app.models.product import Product, ProductBundleItem, ProductMaterial
from app.models.product_stock_event import ProductStockEvent, ProductStockEventType
from app.models.product_category import ProductCategory
from app.models.purchase import (
    MaterialPurchase,
    MaterialPurchaseReceipt,
    Purchase,
    PurchaseStatus,
    PurchaseTrackingNumber,
)
from app.models.shipping_profile import PriceEventSource, ShippingProfile, ShippingProfilePriceEvent
from app.models.sku_alias import SkuAlias
from app.models.stock_adjustment import StockAdjustment, StockAdjustmentMode
from app.models.stock_take import StockTake, StockTakeLine, StockTakeLineStatus, StockTakeStatus
from app.models.supplier import Supplier
from app.models.variant import ProductVariant, ProductVariantMaterial

__all__ = [
    "Base",
    "PlatformFieldLimit",
    "ProductAttributeValueCode",
    "ListingProfile",
    "ProductPlatformSettings",
    "BackupSettings",
    "Colour",
    "Material",
    "LegacyMaterialCategory",
    "MaterialCategory",
    "MaterialUnit",
    "MaterialUnitRow",
    "MaterialAdjustment",
    "MaterialAdjustmentMode",
    "MaterialSubstitute",
    "MaterialSubstituteUsage",
    "MaterialType",
    "MaterialCategoryABC",
    "ProductCategory",
    "ProductCategoryABC",
    "ABCClass",
    "ABCScope",
    "ABCTierSetting",
    "Manufacturer",
    "Supplier",
    "Purchase",
    "PurchaseStatus",
    "MaterialPurchase",
    "MaterialPurchaseReceipt",
    "PurchaseTrackingNumber",
    "Product",
    "ProductMaterial",
    "ProductBundleItem",
    "ProductPriceSnapshot",
    "ProductVariant",
    "ProductVariantMaterial",
    "ProductKittingMaterial",
    "ProductVariantKittingMaterial",
    "DefaultKittingMaterial",
    "OrderKittingOverride",
    "OrderKittingAllocation",
    "Build",
    "BuildFailedConsumption",
    "ProductStockEvent",
    "ProductStockEventType",
    "ProductAsset",
    "AssetFileType",
    "AssetType",
    "ProductFileType",
    "Listing",
    "ListingPlatform",
    "Order",
    "OrderLine",
    "OrderStatus",
    "OrderLineReturn",
    "ReturnDisposition",
    "ReturnScope",
    "ReturnSource",
    "OrderLineSubstitution",
    "OrderReplacementParcel",
    "OrderReplacementParcelItem",
    "OrderPostageCharge",
    "ReplacementParcelReason",
    "ReplacementParcelSource",
    "PostageChargeSource",
    "AllocationEvent",
    "AllocationEventType",
    "PlatformConnection",
    "PlatformApiUsage",
    "PlatformAppCredential",
    "PlatformEnvironment",
    "PlatformListingPush",
    "ListingPushStatus",
    "PlatformSyncRun",
    "SyncRunMode",
    "SyncRunStatus",
    "SkuAlias",
    "StockAdjustment",
    "StockAdjustmentMode",
    "Location",
    "PickLineState",
    "PickRun",
    "PickRunLine",
    "PickRunOrder",
    "StockLimit",
    "TopUpSkip",
    "PlacementEvent",
    "PlacementEventKind",
    "StockPlacement",
    "PutAwayOptOut",
    "StockTake",
    "StockTakeLine",
    "StockTakeStatus",
    "StockTakeLineStatus",
    "PlatformFeeComponent",
    "FeeBasis",
    "MarginFeeConfig",
    "MarginFeeSource",
    "ShippingProfile",
    "ShippingProfilePriceEvent",
    "PriceEventSource",
    "GeneralSettings",
    "CurrencyCode",
    "Notification",
    "NotificationAlertState",
    "NotificationCategory",
    "NotificationDeliveryMode",
    "NotificationSettings",
    "NotificationTypeSettings",
    "NotificationUrgency",
    "SummaryFrequency",
    "ALERT_TYPES",
    "DEFAULT_IMMEDIATE_ALERT_TYPES",
]

# Registers the before_flush listener that keeps single-placement items' location quantities in
# step with their stock. Last, so every model it touches is already loaded.
import app.services.placement_hooks  # noqa: E402,F401
