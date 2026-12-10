#!/usr/bin/env python

from pathlib import Path

from setuptools import find_packages, setup


setup(name='pocl_binary_distribution',
      version='7.2',
      description='Prebuilt PoCL CPU OpenCL runtime for PyOpenCL on Linux x86-64',
      long_description=Path(__file__).with_name('README.md').read_text(encoding='utf-8'),
      long_description_content_type='text/markdown',
      author='Isuru Fernando',
      author_email='isuruf@gmail.com',
      url='https://github.com/inducer/ocl-wheels',
      project_urls={
          'Issues': 'https://github.com/inducer/ocl-wheels/issues',
          'PoCL': 'https://portablecl.org/',
          'PyOpenCL documentation': 'https://documen.tician.de/pyopencl/',
      },
      packages=find_packages(),
     )
