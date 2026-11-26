from django import template
from django.utils.safestring import mark_safe
from django.urls import reverse
from django.conf import settings

register = template.Library()

@register.simple_tag
def number_of_results_with_paging(
        number_of_search_results, job_id, result_no
        ):
    n = number_of_search_results
    res_in_page = settings.GTALIGN_MAX_N_RESULTS_IN_PAGE
    if n <= res_in_page:
        link = format_detailed_results_link(
            job_id, result_no, 0, str(n)
            )
        return_value = link
    else:
        # If there are more results than suitable for one page, paging is
        # necessary.
        number_of_parts_minus_1 = n // res_in_page
        number_of_parts = number_of_parts_minus_1 + 1
        return_value = str(n) + '<br> ('
        rv_parts = []
        for part_no in range(0, number_of_parts):
            start = part_no * res_in_page + 1
            if start > number_of_search_results:
                continue
            end = start - 1 + res_in_page
            if end > number_of_search_results:
                end = number_of_search_results
            rv_part = format_detailed_results_link(
                job_id, result_no, part_no, f'{start}-{end}'
                )
            rv_parts.append(rv_part)
            print(rv_part)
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

