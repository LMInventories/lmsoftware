"""What this company's admins can see about their link to the InspectPro Platform."""
from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required

from services import platform

platform_link_bp = Blueprint('platform_link', __name__)


@platform_link_bp.route('/status', methods=['GET'])
@jwt_required()
def link_status():
    return jsonify(platform.status())
