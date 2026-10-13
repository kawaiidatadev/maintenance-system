from app import db
from datetime import datetime

class LicenseLimit(db.Model):
    __tablename__ = 'license_limits'
    id = db.Column(db.Integer, primary_key=True)
    limit_type = db.Column(db.String(50), unique=True, nullable=False)
    max_records = db.Column(db.Integer, nullable=False)  # 0 = ilimitado
    current_count = db.Column(db.Integer, default=0)
    last_reset = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<LicenseLimit {self.limit_type}: {self.current_count}/{self.max_records}>'