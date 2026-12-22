import os
import copy

from django.shortcuts import render, redirect, get_object_or_404
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, \
        QueryDict
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.csrf import csrf_exempt

from . import models
from . import default
from apps.core import utils
from apps.core.models import get_databases_for


def input(request):
    "View to input GTalign query and settings"
    from .forms import StructureInputForm

    if request.method == 'POST':
        form = StructureInputForm(request.POST, request.FILES)
        if form.is_valid():
            new_job = models.process_input_data(
                form.cleaned_data, request.FILES
                )
            return redirect('gtalign_results', job_id=new_job.name)
    else:
        form = StructureInputForm()
    context = {
        'form': form,
        'page_title': 'GTalign-web',
        'search_method': 'gtalign',
        'example_str': mark_safe(models.read_example_structure())
        }
    return render(request, 'structure_search/input.html', context)


def results(request, job_id):
    job = get_object_or_404(models.Job, name=job_id)
    print(job)
    finished, removed, status_msg, errors, refresh = job.status_info()
    method_used = 'GTcomplex' if job.is_complex_job else 'GTalign'
    page_title = '%s results - %s' % (method_used, job.nice_name())
    input_url = job.input_file_download_url()
    input_url_a = mark_safe(f'<a href="{input_url}">Download input</a>')
    if finished and not removed:
        summary = job.results_summary()
        context = {
            'job': job,
            'page_title': page_title,
            'results_summary': summary,
            'sequences': [r.input_description for r in summary],
            'sequence_no': None,
            'job_input': input_url_a,
            'job_options': job.read_input_file('options'),
            'active': 'summary',
            'errors': errors,
            }
        return render(request, 'structure_search/results_all.html', context)
    else:
        context = {
            'job': job,
            'page_title': page_title,
            'status_msg': status_msg,
            'reload': refresh,
            'log': '' if removed else job.calculation_log,
            'errors': '' if removed else errors,
            'job_options': '' if removed else job.read_input_file('options'),
            'job_input': '' if removed else input_url_a,
            'sequences': [],
            'active': 'not_finished',
            }
        return render(request, 'jobs/not_finished_or_removed.html', context)


def detailed(request, job_id, result_no, part_no):
    job = utils.get_object_or_404_for_removed_also(models.Job, name=job_id)
    print(job)
    results_file = job.results_file_path(
        job.read_results_lst()[result_no]['results_json']
        )
    results, json_error = utils.read_json_file(results_file)
    options_str = job.read_input_file('options')
    results[job.first_results_header()]['sort_order'] = \
        models.parse_gtalign_job_options(options_str)['--sort']
    number_of_search_results = len(
        results[job.first_results_header()]['search_results']
        )
    processed_results = models.prepare_results_json(
        results, job.first_results_header(), part_no
        )
    query_desc = job.structure_headers()[result_no]
    page_title = 'GTalign results - %s - %s' % (job.nice_name(), query_desc)
    start, end = models.results_part_start_and_end(part_no, job.is_complex_job)
    context = {
        'job': job,
        'page_title': page_title,
        'results': processed_results,
        'sequences': job.structure_headers(),
        'parts': models.prepare_results_parts_descriptions(
            number_of_search_results, job.is_complex_job
            ),
        'sequence_no': result_no,
        'active': 'detailed',
        'active_part': part_no,
        'structure_models': None,
        'generated_msas': job.get_generated_msas().get(result_no, []),
        'aligned_structures_url_pattern': reverse(
            'gtalign_aligned_structures_without_hit',
            kwargs={'structure_search_job_id': job.name, 'result_no': result_no,}
            ),
        'start': start,
        'end': end,
        }
    return render(request, 'structure_search/results.html', context)


# Download functions
def download_input(request, job_id, result_no=None):
    job = utils.get_object_or_404_for_removed_also(models.Job, name=job_id)
    if result_no is None:
        fname = job.get_input_file(job.query_suffix())
    else:
        fname, unused_ext = job.input_structure_file_for_result(result_no)
    return FileResponse(open(fname, 'rb'))


def download_results(request, job_id, result_no=None):
    job = get_object_or_404(models.Job, name=job_id)
    if job.status != job.FINISHED:
        raise Http404
    if result_no is None:
        # Retrieving all results file
        results_file = job.results_file_path(job.get_output_name()+'.tar.gz')
        if os.path.isfile(results_file):
            return FileResponse(open(results_file, 'rb'))
        else:
            raise Http404
    else:
        # Retrieving JSON for a result of specific query
        results_file = job.results_file_path(
            job.read_results_lst()[result_no]['results_json']
            )
        results, json_error = utils.read_json_file(results_file)
        response = JsonResponse(results, json_dumps_params={'indent': 1})
        response['Content-Disposition'] = \
                'attachment; filename=%s_%s.json' % (job.name, result_no)
        return response


# API functions
@csrf_exempt
def api_submit(request, gtcomplex=False):
    if request.method == 'POST':
        # Implemented in the same way as submitting to COMER web server
        input_data_and_settings = QueryDict(mutable=True)
        input_data_and_settings.update(copy.deepcopy(default.settings))
        input_data_and_settings.update(request.POST)
        if gtcomplex:
            database = get_databases_for('gtalign', ['asm'])[0][0]
            print(database)
        else:
            database = get_databases_for('gtalign', ['pdb_mmcif'])[0][0]
        input_data_and_settings.setdefault(
            'database', database
            )
        from .forms import StructureInputForm, ComplexStructureInputForm
        if gtcomplex:
            form = ComplexStructureInputForm(input_data_and_settings,
                                             request.FILES)
        else:
            form = StructureInputForm(input_data_and_settings, request.FILES)
        result = {}
        if form.is_valid():
            new_job = models.process_input_data(
                form.cleaned_data, request.FILES, gtcomplex=gtcomplex
                )
            result['success'] = True
            result['job_id'] = new_job.name
        else:
            result['success'] = False
            result['form_errors'] = dict(form.errors.items())
    else:
        result = {'success': False}
    return JsonResponse(result)


def api_available_databases(request, monomer=True):
    if monomer:
        databases = get_databases_for('gtalign', ignore_dbs=['asm'])
    else:
        databases = get_databases_for('gtalign', db=['asm'])
    result = {'databases': []}
    for (setting, description) in databases:
        r = {}
        r['description'] = description
        r['server_name'] = setting
        result['databases'].append(r)
    return JsonResponse(result)


def api_job_status(request, job_id):
    result = {}
    result['job_id'] = job_id
    try:
        job = utils.get_object_or_404_for_removed_also(models.Job, name=job_id)
    except Http404:
        result['success'] = False
        return JsonResponse(result)
    result['success'] = True
    result['description'] = job.description
    finished, removed, status_msg, errors, refresh = job.status_info()
    result['job_status'] = status_msg
    result['error_log'] = errors
    if removed:
        pass
    elif finished:
        result['number_of_results'] = job.number_of_successful_queries
        result['log'] = job.calculation_log
        result['web_url'] = reverse(
            'gtalign_results', kwargs={'job_id': job_id}
            )
        result['download_url'] = reverse(
            'download_gtalign_results_zip', kwargs={'job_id': job_id}
            )
        result['download_input_url'] = reverse(
            'gtalign_download_input',  kwargs={'job_id': job_id}
            )
    else:
        if job.status == job.FAILED:
            pass
        else:
            result['log'] = job.calculation_log
    return JsonResponse(result)


# GTcomplex search functions
def input_complex(request):
    "View to input GTcomplex query and settings"
    from .forms import ComplexStructureInputForm

    if request.method == 'POST':
        form = ComplexStructureInputForm(request.POST, request.FILES)
        if form.is_valid():
            new_job = models.process_input_data(
                form.cleaned_data, request.FILES, gtcomplex=True
                )
            return redirect('gtalign_results', job_id=new_job.name)
    else:
        form = ComplexStructureInputForm()
    context = {
        'form': form,
        'page_title': 'GTalign-web',
        'search_method': 'gtcomplex',
        'example_str': mark_safe(models.read_example_structure())
        }
    return render(request, 'structure_search/input.html', context)


