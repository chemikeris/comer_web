import sys
import os
import shutil
import logging
import tarfile
import glob
import subprocess
import gzip

from django.db import models
from django.conf import settings
from django.urls import reverse

from apps.core.models import SearchJob, generate_job_name, Databases
from apps.core.utils import read_json_file, format_gtalign_description, \
        correct_structure_file_path, split_gtalign_description, \
        gtalign_result_file_extension, get_pdb_chain_annotation, is_gzipped, \
        get_superposed_structure
from comer_web import calculation_server

class Job(SearchJob):
    "GTalign search job"
    is_complex_job = models.BooleanField()

    def method(self):
        if self.is_complex_job:
            return 'gtcomplex'
        else:
            return 'gtalign'

    def server(self):
        return 'GTalign-web'

    def query_suffix(self):
        return 'tar'

    def process(self):
        return 'gtalign'

    def task(self):
        app_label = self._meta.app_label
        if self.is_complex_job:
            return 'complex_'+app_label
        else:
            return app_label

    def uri(self):
        uri = reverse('gtalign_results', args=[self.name])
        return settings.BASE_URL+uri

    def write_sequences(self):
        logging.error('Structure search job cannot write sequences!')

    def read_results_lst_files_line(self, files_line):
        "Reading results lst line for GTalign search job"
        rf = {}
        rf['results_json'] = files_line[0]
        rf['structure_description'] = files_line[1]
        rf['structure_length'] = files_line[2]
        return rf

    def summarize_results_for_query(self, results_files):
        return StructureSearchResultsSummary(self, results_files)

    def structure_headers(self):
        structures = []
        results_files = self.read_results_lst()
        for i, rf in enumerate(results_files):
            s = self.summarize_results_for_query(rf)
            structures.append(s.input_description)
        return structures

    def aligned_structures_subdirectory(self):
        aligned_structures_subdirectory = os.path.join(
            self.get_directory(), 'aligned_structures'
            )
        if not os.path.isdir(aligned_structures_subdirectory):
            os.makedirs(aligned_structures_subdirectory)
        return aligned_structures_subdirectory

    def aligned_structure_file_exists(self, result_no, hit_no=None):
        if hit_no is None:
            # Input file is taken from results file.
            query_structure_description = \
                self.read_results_lst()[result_no]['structure_description']
            ext = gtalign_result_file_extension(query_structure_description)
            aligned_file_name = '%s_input_%s.%s' % (self.name, result_no, ext)
        else:
            results_json_file = self.results_file_path(
                self.read_results_lst()[result_no]['results_json']
                )
            results, json_err = read_json_file(results_json_file)
            results = results[self.first_results_header()]['search_results']
            hit_record = results[hit_no]['hit_record']
            description = format_gtalign_description(
                hit_record['reference_description']
                )
            description = description.split()[0]
            ext = gtalign_result_file_extension(
                hit_record['reference_description']
                )
            aligned_file_name = '%s_%s_%s.%s' % (self.name,
                                                  result_no,
                                                  description,
                                                  ext)
        result_file_path = os.path.join(
            self.aligned_structures_subdirectory(), aligned_file_name
            )
        if os.path.isfile(result_file_path):
            logging.info('Using already aligned structure file %s',
                         result_file_path)
            return True, result_file_path, ext
        else:
            return False, result_file_path, ext

    def input_file_download_url(self):
        return reverse('gtalign_download_input', args=[self.name])

    def input_structure_file_for_result(self, result_no):
        "Generate name of file with input structure (exact model and chain)"
        exists, result_file_path, ext = self.aligned_structure_file_exists(
            result_no
            )
        if exists:
            return result_file_path, ext
        # Reading config file
        config = calculation_server.read_config_file()
        results_lst = self.read_results_lst()
        # Preparing query structure data.
        query_structure_description = results_lst[result_no]['structure_description']
        query_remote_dir = config['comer-ws-backend_path']['jobs_directory']
        query_dir = self.get_directory()
        # Path to query file is sometimes truncated in the query structure
        # description, this needs to be corrected.
        if query_structure_description.startswith('...'):
            fname_and_suffix = os.path.basename(query_structure_description)
            # Sometimes query descriptions are even more truncated, let's try
            # to fix it.
            if fname_and_suffix.startswith('...'):
                fname_and_suffix = fname_and_suffix.split('.tar:')[1]
                fname_and_suffix = '%s.tar:%s' % (self.name, fname_and_suffix)
            query_structure_description = os.path.join(
                query_remote_dir, self.name, fname_and_suffix
                )
        query = correct_structure_file_path(
            query_structure_description, query_remote_dir, query_dir+'/',
            ('%s.tar:' % self.name, 'input/')
        )
        print(
            'Creating GTalign query structure file for %s, result %s.' % \
                (self.name, result_no)
            )
        # For multimer, simply copying the input file.
        if self.is_complex_job:
            if is_gzipped(query['file']):
                with open(result_file_path, 'wb') as out_f:
                    with gzip.open(query['file'], 'rb') as in_f:
                        out_f.write(in_f.read())
                        out_f.flush()
            else:
                shutil.copy(query['file'], result_file_path)
        else:
            # For monomers, using code from calculation backend module to get
            # the necessary chain.
            gtalign_backend_directory = os.path.join(
                config['local_paths']['gtalign_backend'], 'bin'
                )
            aligner = os.path.join(gtalign_backend_directory, 'superpose1.pl')
            get_superposed_structure(
                aligner, query['file'], result_file_path, chain=query['chain'],
                model=query['model']
                )
        return result_file_path, ext

    def input_structure_file_format(self, result_no):
        unused_filename, input_ext = self.input_structure_file_for_result(
            result_no
            )
        if input_ext == 'cif':
            input_format = 'mmcif'
        elif input_ext.startswith('pdb'):
            input_format = 'pdb'
        else:
            input_format = input_ext
        return input_format

    def result_structure_file_format(self, result_no, hit_no):
        results_json_file = self.results_file_path(
            self.read_results_lst()[result_no]['results_json']
            )
        results, json_err = read_json_file(results_json_file)
        results = results[self.first_results_header()]['search_results']
        hit_record = results[hit_no]['hit_record']
        ext = gtalign_result_file_extension(
            hit_record['reference_description']
            )
        if ext == 'cif':
            result_format = 'mmcif'
        else:
            result_format = 'pdb'
        return result_format


class StructureSearchResultsSummary:
    def __init__(self, job, results_data):
        r = results_data
        json_file = job.results_file_path(r['results_json'])
        results_json, err = read_json_file(json_file, job.method()+'_search')
        input_structure_data = split_gtalign_description(
            r['structure_description']
            )
        structure_file = input_structure_data[0]
        self.structure_file = structure_file.split(':')[-1]
        self.chain = input_structure_data[1]
        self.model = input_structure_data[2]
        if job.is_complex_job:
            self.number_of_chains = results_json['query']['n_chains']
            self.input_description = '%s M:%s' % (
                self.structure_file, self.model)
        else:
            self.number_of_chains = 1
            self.input_description = '%s Chain:%s M:%s' % (
                self.structure_file, self.chain, self.model)
        self.input_length = r['structure_length']
        self.number_of_results = len(results_json['search_results'])


def process_input_data(input_data, input_files, example=False, gtcomplex=False):
    "Process input data for GTalign search"
    structure_str = input_data.pop('structure')
    email = input_data.pop('email')
    description = input_data.pop('description')
    database = input_data.pop('database')
    try:
        input_query_files = input_files.getlist('input_query_files')
    except (KeyError, AttributeError):
        input_query_files = []
    del input_data['input_query_files']
    job_name = example or generate_job_name()
    new_job = Job.objects.create(
        name=job_name, email=email, description=description,
        is_complex_job=gtcomplex
        )
    # Writing input files.
    input_directory = os.path.join(new_job.get_directory(), job_name, 'input')
    os.makedirs(input_directory)
    if structure_str:
        structure_str = structure_str.lstrip()
        if structure_str.startswith('data_'):
            extension = '.cif'
        elif structure_str.startswith('#'):
            input_lines = structure_str.splitlines()
            format_found = False
            parsing = False
            line, input_lines = input_lines[0], input_lines[1:]
            while not format_found and input_lines:
                if line.startswith('#'):
                    line, input_lines = input_lines[0], input_lines[1:]
                    continue
                else:
                    if line.startswith('data_'):
                        extension = '.cif'
                    else:
                        extension = '.pdb'
                    format_found = True
            if not format_found:
                extension = '.pdb'
        else:
            extension = '.pdb'
        fname = os.path.join(input_directory, job_name+extension)
        with open(fname, 'w') as f:
            f.write(structure_str)
    for query_file in input_query_files:
        if tarfile.is_tarfile(query_file):
            tar = tarfile.open(fileobj=query_file)
            tar.extractall(input_directory, filter='data')
            working_dir = os.getcwd()
            os.chdir(input_directory)
            for fname in os.listdir(input_directory):
                shutil.move(fname, fname.replace(' ', '_'))
            os.chdir(working_dir)
        else:
            fname = os.path.join(
                input_directory, query_file.name.replace(' ', '_')
                )
            with open(fname, 'wb') as f:
                f.write(query_file.read())
    input_archive_file = os.path.join(new_job.get_directory(), job_name+'.tar')
    with tarfile.open(input_archive_file, 'w') as tf:
        for fname in os.listdir(input_directory):
            tf.add(os.path.join(input_directory, fname), arcname=fname)
    save_gtalign_settings(
        new_job.get_input_file('options'), database, input_data, gtcomplex
        )
    return new_job


def save_gtalign_settings(
        settings_file, database, input_settings, gtcomplex=False
        ):
    default_settings_file = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), 'default_settings.txt'
        )
    if gtcomplex:
        additional_settings_file = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            'default_settings_gtcomplex.txt'
            )
    else:
        additional_settings_file = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            'default_settings_gtalign.txt'
            )
    shutil.copy(default_settings_file, settings_file)
    with open(settings_file, 'a') as f:
        with open(additional_settings_file) as af:
            f.write(af.read())
        for setting, value in input_settings.items():
            if setting.startswith('pre'):
                s = setting.replace('pre', 'pre-')
            elif setting == 'nhits':
                s = setting
                f.write(f'--nalns={value}\n')
            elif setting == 'nogaps':
                s = 'no-deletions'
            else:
                s = setting
            if isinstance(value, bool):
                if value:
                    f.write(f'--{s}\n')
            else:
                f.write(f'--{s}={value}\n')
        method_description = 'gtcomplex' if gtcomplex else 'gtalign'
        f.write('%s_db = %s\n' % (method_description, database))


def parse_gtalign_job_options(options_file_contents):
    options = {}
    for line in options_file_contents.splitlines():
        opt = line.rstrip().split('=')
        if len(opt) == 1:
            options[opt[0]] = True
        else:
            key = opt[0].strip()
            value = opt[1].strip()
            options[key] = value
    return options


def prepare_results_json(results_json, first_header, part_no):
    "Remove unnecessary and add additional data from GTalign results JSON"
    res = results_json[first_header]
    if first_header.startswith('gtcomplex'):
        gtcomplex_results = True
    else:
        gtcomplex_results = False
    start, end = results_part_start_and_end(part_no, gtcomplex_results)
    new_summaries = []
    new_res = []
    for i, hit_record in enumerate(res['search_results'][start:end]):
        hr = hit_record['hit_record']
        description, annotation = format_gtalign_description(
            hr['reference_description'], get_annotation=True
            )
        hr['reference_description'] = description
        hr['reference_annotation'] = annotation
        res['search_summary'][i]['summary_entry']['description'] = description
        new_summaries.append(res['search_summary'][i])
        if gtcomplex_results:
            pdb_id = description.split('_')[0]
            for chain_alignment in hr['alignment_section']:
                c_ali = chain_alignment['chain_alignment_entry']
                c_ali['reference_description'] = '%s_%s' % (
                    pdb_id, c_ali['refrn_chain']
                    )
                c_ali['reference_annotation'] = \
                    get_pdb_chain_annotation(pdb_id, c_ali['refrn_chain'])
        new_res.append(hit_record)
    res['search_summary'] = new_summaries
    res['search_results'] = new_res
    return results_json


def read_example_structure():
    example_structure_fname = '7wwv_A.pdb'
    example_structure_file = os.path.join(
        settings.BASE_DIR, 'doc', example_structure_fname
        )
    with open(example_structure_file) as f:
        return f.read()


def results_part_start_and_end(part_no, complex_job):
    n_results_in_page = number_of_results_in_page(complex_job)
    start = part_no * n_results_in_page
    end = (part_no + 1) * n_results_in_page
    return start, end


def prepare_results_parts_descriptions(n_results, complex_job):
    res_in_page = number_of_results_in_page(complex_job)
    number_of_parts, remainder = divmod(n_results, res_in_page)
    if remainder:
        number_of_parts += 1
    parts = []
    for part_no in range(0, number_of_parts):
        start = part_no * res_in_page + 1
        if start > n_results:
            continue
        end = start - 1 + res_in_page
        if end > n_results:
            end = n_results
        parts.append(f'{start}-{end}')
    return parts


def number_of_results_in_page(complex_job):
    if complex_job:
        return settings.GTCOMPLEX_MAX_N_RESULTS_IN_PAGE
    else:
        return settings.GTALIGN_MAX_N_RESULTS_IN_PAGE

