"""Consultor pasivo de builds para Warframe (PublicExport ES/EN + Arsenyx + OCR de Mejoras)."""

from relicscanner.builds.catalog import (
    BuildsCatalog,
    EquipmentItem,
    EquipmentMatch,
    UpgradeCatalogEntry,
)
from relicscanner.builds.client import (
    ArcaneEntry,
    ArsenyxClient,
    BuildDetail,
    BuildSummary,
    BuildVariant,
    CapacityFit,
    ModSlotEntry,
    assess_capacity_fit,
)
from relicscanner.builds.polarity import (
    POLARITY_DISPLAY_NAMES,
    POLARITY_SHORT_LABELS,
    AlignedBuildLayout,
    SlotAssignment,
    align_variant_to_polarities,
    detect_slot_polarities,
    polarity_display_name,
    slot_display_tag,
)
from relicscanner.builds.upgrade_ocr import (
    UpgradeScanResult,
    UpgradeScreenScanner,
    parse_capacity_text,
    parse_upgrade_header,
)

__all__ = [
    "AlignedBuildLayout",
    "ArcaneEntry",
    "ArsenyxClient",
    "BuildDetail",
    "BuildSummary",
    "BuildVariant",
    "BuildsCatalog",
    "CapacityFit",
    "EquipmentItem",
    "EquipmentMatch",
    "ModSlotEntry",
    "POLARITY_DISPLAY_NAMES",
    "POLARITY_SHORT_LABELS",
    "SlotAssignment",
    "UpgradeCatalogEntry",
    "UpgradeScanResult",
    "UpgradeScreenScanner",
    "align_variant_to_polarities",
    "assess_capacity_fit",
    "detect_slot_polarities",
    "parse_capacity_text",
    "parse_upgrade_header",
    "polarity_display_name",
    "slot_display_tag",
]
