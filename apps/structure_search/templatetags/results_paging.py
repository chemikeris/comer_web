from django import template
from django.utils.safestring import mark_safe
from django.urls import reverse

from apps.structure_search.models import prepare_results_parts_descriptions, \
        number_of_results_in_page

register = template.Library()

@register.simple_tag
def number_of_results_with_paging(
        number_of_search_results, job_id, result_no, complex_job
        ):
    n = number_of_search_results
    res_in_page = number_of_results_in_page(complex_job)
    if n <= res_in_page:
        link = format_detailed_results_link(
            job_id, result_no, 0, str(n)
            )
        return_value = link
    else:
        # If there are more results than suitable for one page, paging is
        # necessary.
        descriptions = prepare_results_parts_descriptions(n, complex_job)
        return_value = str(n) + '<br> ('
        rv_parts = []
        for part_no, interval_description in enumerate(descriptions):
            rv_part = format_detailed_results_link(
                job_id, result_no, part_no, interval_description
                )
            rv_parts.append(rv_part)
        return_value += ', '.join(rv_parts)
        return_value += ')'
    return mark_safe(return_value)


def format_detailed_results_link(job_id, result_no, part_no, txt):
    link = '<a href="'
    link += reverse(
        'gtalign_detailed',
        kwargs={
            'job_id': job_id,
            'result_no': result_no,
            'part_no': part_no
            }
        )
    link += '">'
    link += txt
    link += '</a>'
    return link

