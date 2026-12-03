import pytest

import bc_time
from bc_time import RequestStatus
from bc_time.api.constants.api import Api as ApiConstants
from bc_time.api.enumerators.content_type import ContentType

from conftest import CRYPT_KEY

SUCCESS = {'status': RequestStatus.success, 'data': [{'uid': 1}]}

READ_METHODS = {'get_one', 'get_many', 'get_all_using_pagination'}
WRITE_METHODS = {'create', 'create_many', 'update', 'update_many'}
GROUP_METHODS = {
    'add_visitor_to_group',
    'remove_visitor_from_group',
    'get_all_members_using_pagination',
}

# The class, its content type and the methods that it is to offer.
OBJECTS = [
    (bc_time.ApiAuthorisations, ContentType.api_authorisation, READ_METHODS),
    (bc_time.Branches, ContentType.branch, READ_METHODS | WRITE_METHODS),
    (bc_time.Controllers, ContentType.controller,
     READ_METHODS | WRITE_METHODS),
    (bc_time.DailyOvertimeData, ContentType.daily_overtime_data,
     READ_METHODS),
    (bc_time.Departments, ContentType.department,
     READ_METHODS | WRITE_METHODS),
    (bc_time.Devices, ContentType.device, READ_METHODS | WRITE_METHODS),
    (bc_time.EmployeeLeave, ContentType.employee_leave,
     READ_METHODS | WRITE_METHODS),
    (bc_time.Employees, ContentType.employee, READ_METHODS | WRITE_METHODS),
    (bc_time.MobileAttendanceDevices, ContentType.mobile_attendance_device,
     {'get_one'}),
    (bc_time.MobileAttendanceSelfServiceDevices,
     ContentType.mobile_attendance_self_service_device,
     {'get_all_using_pagination'}),
    (bc_time.PeriodOvertimeData, ContentType.period_overtime_data,
     READ_METHODS),
    (bc_time.RawAttendance, ContentType.raw_attendance,
     {'create', 'create_many'}),
    (bc_time.Users, ContentType.user, READ_METHODS),
    (bc_time.VisitorGroups, ContentType.visitor_group,
     READ_METHODS | WRITE_METHODS | GROUP_METHODS),
    (bc_time.VisitorSecurityAreaOccupantsData,
     ContentType.visitor_security_area_occupant, READ_METHODS),
    (bc_time.Visitors, ContentType.visitor, READ_METHODS | WRITE_METHODS),
]
OBJECT_IDS = [object_class.__name__ for object_class, _, _ in OBJECTS]


@pytest.fixture
def api(make_api) -> bc_time.Api:
    return make_api(crypt_key=CRYPT_KEY)


@pytest.mark.parametrize(
    'object_class, content_type_id, methods',
    OBJECTS,
    ids=OBJECT_IDS
)
def test_object(api, object_class, content_type_id, methods):
    time_object = object_class(api)
    assert time_object.api is api
    all_methods = READ_METHODS | WRITE_METHODS | GROUP_METHODS
    for method in all_methods:
        assert hasattr(time_object, method) == (method in methods), method
    calls = {
        'get_one': lambda: time_object.get_one(5),
        'get_many': lambda: time_object.get_many([5, 6]),
        'get_all_using_pagination': (
            lambda: time_object.get_all_using_pagination(page=2)
        ),
        'create': lambda: time_object.create({'name': 'Jo'}),
        'create_many': lambda: time_object.create_many([{'name': 'Jo'}]),
        'update': lambda: time_object.update(5, {'name': 'Jo'}),
        'update_many': lambda: time_object.update_many([{'uid': 5}]),
    }
    for method in sorted(methods - GROUP_METHODS):
        api.session.api_responses.append(SUCCESS)
        assert calls[method]() == SUCCESS, method
        sent_data = api.session.sent_data()
        assert sent_data['content_type_id'] == content_type_id, method


def test_every_object_is_tested():
    exported_objects = {
        value for value in vars(bc_time).values()
        if isinstance(value, type)
        and value.__module__.startswith('bc_time.api.objects.')
    }
    tested_objects = {object_class for object_class, _, _ in OBJECTS}
    tested_objects |= {bc_time.CompanyProfiles, bc_time.Settings}
    assert exported_objects == tested_objects


def test_get_one(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Employees(api).get_one(5)
    assert api.session.api_requests[0]['method'] == 'get'
    assert api.session.sent_data()['content_uid'] == 5


def test_get_many(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Employees(api).get_many([5, 6])
    assert api.session.sent_data()['content_uid'] == '5,6'


def test_get_all_using_pagination(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Employees(api).get_all_using_pagination(
        filters={'filter_status': bc_time.Status.active},
        page=2,
        row_count=10
    )
    sent_data = api.session.sent_data()
    assert sent_data['content_uid'] == ApiConstants.UID_GET_ALL
    assert sent_data['page'] == 2
    assert sent_data['row_count'] == 10
    assert sent_data['filter_status'] == 1


def test_create(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Visitors(api).create({'name': 'Jo'})
    sent_data = api.session.sent_data()
    assert api.session.api_requests[0]['method'] == 'post'
    assert 'content_uid' not in sent_data
    assert sent_data['name'] == 'Jo'


def test_create_many(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Visitors(api).create_many([{'name': 'Jo'}, {'name': 'Al'}])
    sent_data = api.session.sent_data()
    assert sent_data['content_uid'] == ApiConstants.UID_POST_MANY
    assert sent_data['data'] == [{'name': 'Jo'}, {'name': 'Al'}]


def test_update(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Visitors(api).update(5, {'name': 'Jo'})
    sent_data = api.session.sent_data()
    assert sent_data['content_uid'] == 5
    assert sent_data['name'] == 'Jo'


def test_update_many(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Visitors(api).update_many([{'uid': 5, 'name': 'Jo'}])
    sent_data = api.session.sent_data()
    assert sent_data['content_uid'] == ApiConstants.UID_POST_MANY
    assert sent_data['data'] == [{'uid': 5, 'name': 'Jo'}]


@pytest.mark.parametrize('add_only', [True, False])
def test_add_visitor_to_group(api, add_only):
    api.session.api_responses.append(SUCCESS)
    bc_time.VisitorGroups(api).add_visitor_to_group(
        group_uid=3,
        visitor_uid=8,
        add_only=add_only
    )
    sent_data = api.session.sent_data()
    assert sent_data['content_type_id'] == (
        ContentType.visitor_group_membership
    )
    assert sent_data['content_uid'] == 3
    assert sent_data['link_uid'] == 8
    assert ('add_only' in sent_data) == add_only


@pytest.mark.parametrize('remove_only', [True, False])
def test_remove_visitor_from_group(api, remove_only):
    api.session.api_responses.append(SUCCESS)
    bc_time.VisitorGroups(api).remove_visitor_from_group(
        group_uid=3,
        visitor_uid=8,
        remove_only=remove_only
    )
    sent_data = api.session.sent_data()
    assert sent_data['content_type_id'] == (
        ContentType.visitor_group_membership
    )
    assert sent_data['content_uid'] == 3
    assert sent_data['link_uid'] == 8
    assert ('remove_only' in sent_data) == remove_only


def test_get_all_members_using_pagination(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.VisitorGroups(api).get_all_members_using_pagination(
        group_uid=3,
        page=2
    )
    sent_data = api.session.sent_data()
    assert sent_data['content_type_id'] == (
        ContentType.visitor_group_membership
    )
    assert sent_data['content_uid'] == 3
    assert sent_data['page'] == 2


def test_api_authorisations_get_current(api):
    api_authorisations = bc_time.ApiAuthorisations(api)
    for method in (
        api_authorisations.get_current,
        api_authorisations.get_current_api_authorisation,
    ):
        api.session.api_responses.append(SUCCESS)
        assert method() == SUCCESS
        sent_data = api.session.sent_data()
        assert sent_data['content_type_id'] == ContentType.api_authorisation
        assert sent_data['content_uid'] is None


def test_company_profiles_confirm_user_email(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.CompanyProfiles(api).confirm_user_email('jo@example.com')
    sent_data = api.session.sent_data()
    assert sent_data['content_type_id'] == (
        ContentType.company_profile_user_membership_email_confirm
    )
    assert sent_data['filter_user_name'] == 'jo@example.com'
    assert sent_data['filter_user_status'] == bc_time.Status.active


def test_company_profiles_get_all_users_using_pagination(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.CompanyProfiles(api).get_all_users_using_pagination(page=4)
    sent_data = api.session.sent_data()
    assert sent_data['content_type_id'] == (
        ContentType.company_profile_user_membership
    )
    assert sent_data['page'] == 4


def test_company_profiles_get_current_company_profile(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.CompanyProfiles(api).get_current_company_profile()
    sent_data = api.session.sent_data()
    assert sent_data['content_type_id'] == (
        ContentType.current_company_profile
    )


def test_settings_get_all_settings(api):
    api.session.api_responses.append(SUCCESS)
    bc_time.Settings(api).get_all_settings()
    assert api.session.sent_data()['content_type_id'] == ContentType.settings


def test_failure_is_passed_on(api, connection_error):
    api.session.api_responses.append(connection_error)
    response_data = bc_time.Employees(api).get_one(5)
    assert response_data['status'] == RequestStatus.no_response
