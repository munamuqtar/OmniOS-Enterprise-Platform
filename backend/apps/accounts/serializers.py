import datetime
import uuid
from django.core.exceptions import ValidationError as DjangoValidationError
from .passwords import validate_password_set_by_admin
from django.db import transaction
from rest_framework import serializers
from apps.access_control.models import Role
from apps.branches.models import Branch
from apps.core.exceptions import FieldPermissionDenied
from .models import User, UserRole, UserBranch

STAFF_ROLES = {"super_admin", "hr", "sales_manager", "finance", "project_manager"}   # created by Super Admin only
WORK_DEPARTMENTS = ["sales", "finance", "project", "hr", "other"]

class MeSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    access = serializers.SerializerMethodField()
    work_department = serializers.CharField(read_only=True)
    branches = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "roles", "access", "work_department", "branches"]

    def get_roles(self, obj):
        return sorted(obj.role_codes)

    def get_access(self, obj):
        return sorted(obj.access)          # roles plus work areas; the screens use the same rules as the server

    def get_branches(self, obj):
        return [{"id": str(b.id), "name": b.name} for b in obj.branches.all()]

class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    role_codes = serializers.ListField(child=serializers.CharField(), write_only=True, required=False)
    branch_ids = serializers.ListField(child=serializers.UUIDField(), write_only=True, required=False)
    work_department = serializers.ChoiceField(choices=WORK_DEPARTMENTS, required=False, write_only=True,
                                              error_messages={"invalid_choice": "Pick Sales, Finance, Project, HR or Other."})
    department = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    branches = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "is_active",
                  "password", "role_codes", "branch_ids", "work_department", "department", "roles", "branches",
                  "created_at"]
        read_only_fields = ["id", "created_at"]

    def get_department(self, obj):
        return obj.work_department

    def get_roles(self, obj):
        return sorted(obj.role_codes)

    def get_branches(self, obj):
        return [{"id": str(b.id), "name": b.name} for b in obj.branches.all()]

    def validate_password(self, value):
        """Employee logins: the simple rule. Any other role, or your own account: the strong policy.
        Checked per field (with the submitted roles), so it is reported together with the other field errors."""
        data = self.initial_data if hasattr(self, "initial_data") else {}
        roles = data.get("role_codes") if "role_codes" in data else (self.instance.role_codes if self.instance else [])
        if not isinstance(roles, (list, tuple, set)):
            roles = []
        probe = self.instance or User(username=data.get("username", ""), email=data.get("email", ""),
                                      first_name=data.get("first_name", ""), last_name=data.get("last_name", ""))
        request = self.context.get("request")
        own = self.instance is not None and request is not None and request.user.pk == self.instance.pk
        try:
            validate_password_set_by_admin(value, roles, user=probe, own_account=own)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def validate_role_codes(self, codes):
        request = self.context.get("request")
        actor = request.user if request is not None else None
        if actor is not None and not actor.is_super_admin and set(codes) != {"employee"}:
            raise FieldPermissionDenied({"role_codes": ["HR can only create users with the Employee role."]})
        found = set(Role.objects.filter(code__in=codes).values_list("code", flat=True))
        missing = set(codes) - found
        if missing:
            raise serializers.ValidationError(f"Unknown roles: {sorted(missing)}")
        return codes

    def validate_branch_ids(self, ids):
        if Branch.objects.filter(id__in=ids).count() != len(set(ids)):
            raise serializers.ValidationError("One or more branches do not exist.")
        return ids

    def validate(self, attrs):
        request = self.context.get("request")
        actor = request.user if request is not None else None
        codes = set(attrs.get("role_codes", []))
        if self.instance is None:
            if not codes:
                raise serializers.ValidationError({"role_codes": ["Pick a role."]})
            if actor is not None and not actor.is_super_admin:      # HR: Employee logins only, in its own branches
                if not set(attrs.get("branch_ids") or []) <= set(actor.branch_ids()):
                    raise serializers.ValidationError({"branch_ids": ["You can only add employees to your own branches."]})
        if "employee" in codes:
            if codes != {"employee"}:
                raise serializers.ValidationError({"role_codes": ["The Employee role cannot be combined with other roles."]})
            has_profile = self.instance is not None and getattr(self.instance, "employee_profile", None) is not None
            if not attrs.get("work_department") and not has_profile:
                raise serializers.ValidationError({"work_department": ["Pick the employee's department."]})
            if not has_profile:
                if len(attrs.get("branch_ids") or []) != 1:
                    raise serializers.ValidationError({"branch_ids": ["An employee belongs to exactly one branch."]})
                from apps.hr.models import Employee
                email = attrs.get("email") or getattr(self.instance, "email", "")
                if Employee.objects.filter(email__iexact=email).exists():
                    raise serializers.ValidationError({"email": ["An employee record already uses this email."]})
        return self._protect_super_admin(attrs)

    def _protect_super_admin(self, attrs):
        """A Super Admin cannot lock themselves (or everyone) out of administration."""
        user, request = self.instance, self.context.get("request")
        if user is None or not user.is_super_admin:
            return attrs
        deactivating = attrs.get("is_active") is False
        dropping_role = "role_codes" in attrs and "super_admin" not in attrs["role_codes"]
        if request is not None and request.user.pk == user.pk:
            if deactivating:
                raise serializers.ValidationError({"is_active": ["You cannot deactivate your own account."]})
            if dropping_role:
                raise serializers.ValidationError({"role_codes": ["You cannot remove your own Super Admin role."]})
        others = User.objects.filter(is_active=True, roles__code="super_admin").exclude(pk=user.pk)
        if (deactivating or dropping_role) and not others.exists():
            raise serializers.ValidationError({"is_active": ["This is the last active Super Admin."]})
        return attrs

    @transaction.atomic
    def create(self, validated):
        password = validated.pop("password", None)
        if not password:
            raise serializers.ValidationError({"password": ["Password is required."]})
        role_codes = validated.pop("role_codes", [])
        branch_ids = validated.pop("branch_ids", [])
        dept = validated.pop("work_department", None)
        user = User.objects.create_user(password=password, **validated)
        self._assign(user, role_codes, branch_ids)
        if "employee" in role_codes:
            self._create_profile(user, branch_ids[0], dept)
        return user

    def _create_profile(self, user, branch_id, dept):
        """An Employee login always has its employee record (department, branch), created in the same transaction."""
        from apps.hr.models import Employee
        Employee.objects.create(user=user, employee_number="EMP-" + uuid.uuid4().hex[:6].upper(),
                                first_name=user.first_name or user.username, last_name=user.last_name,
                                email=user.email, branch_id=branch_id, hire_date=datetime.date.today(),
                                work_department=dept or "other")

    @transaction.atomic
    def update(self, instance, validated):
        password = validated.pop("password", None)
        role_codes = validated.pop("role_codes", None)
        branch_ids = validated.pop("branch_ids", None)
        dept = validated.pop("work_department", None)
        profile = getattr(instance, "employee_profile", None)
        if profile is not None and dept:
            profile.work_department = dept
            profile.save(update_fields=["work_department", "updated_at"])
        elif profile is None and role_codes and "employee" in role_codes:
            self._create_profile(instance, (branch_ids or instance.branch_ids())[0], dept)
        for k, v in validated.items():
            setattr(instance, k, v)
        if password:
            instance.set_password(password)
        instance.save()
        if role_codes is not None:
            UserRole.objects.filter(user=instance).delete()
        if branch_ids is not None:
            UserBranch.objects.filter(user=instance).delete()
        self._assign(instance, role_codes or [], branch_ids or [])
        return instance

    def _assign(self, user, role_codes, branch_ids):
        for role in Role.objects.filter(code__in=role_codes):
            UserRole.objects.get_or_create(user=user, role=role)
        for bid in branch_ids:
            UserBranch.objects.get_or_create(user=user, branch_id=bid)