from app.models.user import User
from app.models.unit import UnitOfMeasure  # noqa: F401
from app.models.equipment import Equipment
from app.models.work_order import WorkOrder
from app.models.attachment import Attachment
from app.models.system import System
from app.models.equipment_reading import EquipmentReading
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.models.notification import Notification
from app.models.report_config import ReportConfig
from app.models.work_order_report import WorkOrderReport
from app.models.standard_activity import StandardActivity
from app.models.preventive_execution_log import PreventiveExecutionLog
from app.models.measurement import SamplingPlan, SamplingStudy, OperatingMonth, ProcessVariable, VariableReading  # noqa: F401
from app.models.personnel import PayrollRate, WorkOrderLabor  # noqa: F401
from app.models.supplier import Supplier  # noqa: F401
from app.models.change_log import ChangeLog  # noqa: F401
from app.blueprints.minutes.models import Minute, MinuteParticipant, MinuteTask, MinuteComment
from .license_limit import LicenseLimit
from .activation_code import ActivationCode
from .currency import Currency, UserCurrencyPreference
from .activity_responsible import ActivityResponsible
from app.models.purchasing import SparePartKit, KitItem, PurchaseOrder, PurchaseOrderLine, PurchaseOrderEvent, Budget  # noqa: E402,F401
from app.models.tech_spec import TechSpec  # noqa: E402,F401
from app.models.measure_point import ActivityMeasurePoint  # noqa: E402,F401
from app.models.ppe import PPEItem, PPERequirement, PPEAssignment  # noqa: E402,F401
from app.models.training import Course, TrainingSession, TrainingRecord  # noqa: E402,F401
