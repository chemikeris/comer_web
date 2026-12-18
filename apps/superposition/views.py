import os
import logging

from django.shortcuts import render, redirect, get_object_or_404
from django.http import FileResponse, Http404, HttpResponse

from . import models

from apps.core import utils

def submit_multiple_superpositions(request):
    if request.method != 'POST':
        raise Http404
    superposition_job = models.save_structure_superposition_job(request.POST)
    return redirect(
        'gtalign_aligned_structures_multiple',
        superposition_job_id=superposition_job.name
        )
 

def aligned_structures(request, structure_search_job_id, result_no, hit_no):
    job = utils.get_object_or_404_for_removed_also(
        models.StructureSearchJob, name=structure_search_job_id
        )
    if job.is_complex_job:
        program_name = 'GTcomplex'
        input_format = job.input_structure_file_format(result_no)
        aligned_format = 'mmcif'
    else:
        program_name = 'GTalign'
        input_format = job.input_structure_file_format(result_no)
        aligned_format = job.result_structure_file_format(result_no, hit_no)
    page_title = '%s results - structure superposition' % program_name
    context = {
        'job': job,
        'page_title': page_title,
        'sequences': job.structure_headers(),
        'generated_msas': job.get_generated_msas().get(result_no, []),
        'result_no': result_no,
        'hit_no': hit_no,
        'input_format': input_format,
        'aligned_format': aligned_format,
        }
    return render(
            request,
            'superposition/aligned_structures.html',
            context
            )


def download_aligned_reference_structure(
        request, structure_search_job_id, result_no, hit_no
        ):
    job = utils.get_object_or_404_for_removed_also(
        models.StructureSearchJob, name=structure_search_job_id
        )
    superposition, created = models.Superposition.objects.get_or_create(
        search_job=job, result_no=result_no, hit_no=hit_no
        )
    structure_file = superposition.prepare_aligned_structure()
    return FileResponse(open(structure_file, 'rb'))


def aligned_structures_multiple(request, superposition_job_id):
    job = get_object_or_404(models.Job, name=superposition_job_id)
    finished, removed, status_msg, errors, refresh = job.status_info()
    page_title = 'GTalign results - download superposed structures'
    context = {
        'errors': errors,
        'superposition_job': job,
        'page_title': page_title,
        'job': job.search_job,
        'log': job.calculation_log,
        'sequence_no': job.result_no,
        'sequences': job.search_job.structure_headers(),
        'generated_msas': job.search_job.get_generated_msas()\
            .get(job.result_no, []),
        }
    if finished:
        return render(
                request,
                'superposition/aligned_structures_multiple.html',
                context
                )
    else:
        not_finished_context = {'status_msg': status_msg, 'reload': refresh}
        context.update(not_finished_context)
        return render(request, 'jobs/not_finished_or_removed.html', context)


def download_aligned_structures_multiple(request, superposition_job_id):
    job = utils.get_object_or_404_for_removed_also(
        models.Job, name=superposition_job_id
        )
    superpositions_file = job.zip_superpositions()
    zip_file = open(superpositions_file, 'rb')
    response = HttpResponse(zip_file, content_type='application/zip')
    response['Content-Disposition'] = \
        'attachment; filename=superposition_%s.zip' % job.name
    return response

