from django.db.models import Q

from apps.leads.api import visible_leads

from .models import Activity, Contact, Deal


def visible_deals(user):
    deals = Deal.objects.select_related("stage", "lead__business")
    return deals if user.has_code("crm.view_all") else deals.filter(owner=user)


def crm_leads(user):
    """Leads a user may work on in the CRM: their own, or all with crm.view_all."""
    if user.has_code("crm.view_all"):
        return visible_leads(user)
    return visible_leads(user).filter(owner=user)


def visible_contacts(user):
    contacts = Contact.objects.all()
    if user.has_code("crm.view_all"):
        return contacts
    mine = Q(business__leads__owner=user) | Q(business__leads__deals__owner=user)
    return contacts.filter(mine).distinct()


def visible_activities(user):
    activities = Activity.objects.all()
    if user.has_code("crm.view_all"):
        return activities
    # A lead owner does not see the timeline of a deal that belongs to someone else.
    return activities.filter(Q(deal__owner=user) | Q(deal=None, lead__owner=user))
